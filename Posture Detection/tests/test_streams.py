import asyncio
import time
from threading import Lock
from unittest.mock import Mock

import cv2
import httpx
import numpy as np
import pytest

import config
import service
from src.sources import Source, load_sources
from src.streams import Stream, Streams


class Capture:
    def __init__(self, count, delay=0):
        self.count = count
        self.delay = delay
        self.reads = 0
        self.closed = False

    def isOpened(self):
        return True

    def get(self, key):
        return 10000

    def read(self):
        time.sleep(self.delay)
        self.reads += 1
        if self.reads > self.count:
            return False, None
        return True, np.full((2, 2, 3), self.reads % 255, dtype=np.uint8)

    def release(self):
        self.closed = True


def wait(condition):
    until = time.monotonic() + 5
    while not condition():
        if time.monotonic() > until:
            pytest.fail("Timed out waiting for state")
        time.sleep(.005)


def model():
    engine = Mock()
    engine.predict.return_value = []
    return engine


def test_sampling_fifo_overflow_and_terminal_release():
    frames = []
    capture = Capture(20)
    stream = Stream(Source("FILE", config.INPUT_VIDEO, stride=2, capacity=3),
                    model(), Lock(), opener=lambda: capture,
                    observe=lambda item: frames.append(item["sequence"]))
    with stream.model_lock:
        stream.start()
        wait(lambda: stream.done)
    stream.join()
    assert frames == [16, 18, 20]
    assert stream.stats.overflow == 7 and stream.stats.peak_depth == 3
    assert capture.closed and stream.state == "ended"


def test_stale_drop_while_model_busy():
    stream = Stream(Source("FILE", config.INPUT_VIDEO, stride=1, max_age_ms=10),
                    model(), Lock(), opener=lambda: Capture(2))
    with stream.model_lock:
        stream.start()
        wait(lambda: stream.done)
        time.sleep(.025)
    stream.join()
    assert stream.stats.expired == 2 and not stream.engine.predict.called


def test_webcam_factory_and_reconnect(monkeypatch):
    first, second = Capture(5, .015), Capture(1000, .01)
    factory = Mock(side_effect=[first, second])
    monkeypatch.setattr(cv2, "VideoCapture", factory)
    stream = Stream(Source("WEBCAM", 3, stride=1), model(), Lock())
    stream.start()
    try:
        wait(lambda: stream.engine.smoother.reset.call_count >= 2)
        assert stream.stats.reconnects == 1
        assert factory.call_count == 2
        factory.assert_called_with(3)
    finally:
        stream.cancel()
        stream.join()
    assert first.closed and second.closed


def test_retry_exhaustion_and_interruptible_backoff():
    for cancel in [True, False]:
        stream = Stream(Source("WEBCAM", 1, retries=1), model(), Lock(),
                        opener=lambda: Capture(0))
        stream.start()
        wait(lambda: stream.status()["state"] == "reconnecting")
        if cancel:
            stream.cancel()
        stream.join(2)
        assert stream.stats.reconnects == 1
        assert stream.state == ("stopped" if cancel else "failed")


def test_inference_failure_releases_capture():
    engine = model()
    engine.predict.side_effect = ValueError("private")
    capture = Capture(500, .005)
    stream = Stream(Source("WEBCAM", 1), engine, Lock(), opener=lambda: capture)
    stream.start()
    stream.join()
    assert stream.state == "failed" and stream.error == "ValueError"
    assert capture.closed


def test_independent_sessions_and_shutdown(monkeypatch):
    monkeypatch.setattr(cv2, "VideoCapture", lambda index: Capture(5000, .005))
    manager = Streams({"a": Source("WEBCAM", 1), "b": Source("WEBCAM", 2)}, model, Lock())
    try:
        for alias in ("a", "b"):
            manager.control(alias, "start")
        a, b = manager.sessions.values()
        assert a.engine is not b.engine
        wait(lambda: a.stats.processed and b.stats.processed)
        paused = manager.control("a", "pause")
        before = b.stats.processed
        wait(lambda: b.stats.processed >= before + 3)
        assert manager.control("a", "status")["processed"] == paused["processed"]
        manager.control("a", "resume")
        wait(lambda: a.stats.processed > paused["processed"])
        assert manager.control("a", "stop")["state"] == "stopped"
        manager.control("a", "start")
        assert a is not manager.sessions["a"]
    finally:
        manager.close()
    assert not any(t.is_alive() for s in manager.sessions.values() for t in s.threads)


def test_stream_api_with_real_file(monkeypatch):
    monkeypatch.setenv("INFERENCE_KEY", "s"*32)
    monkeypatch.setenv("POSEINTEL_SOURCES", "cameras.example.json")

    async def check():
        async with service.lifespan(service.app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app),
                                         base_url="http://test") as client:
                base = "/v1/streams/north"
                assert (await client.post(base+"/start")).status_code == 401
                client.headers["X-Inference-Key"] = "s"*32
                assert (await client.post("/v1/streams/missing/start")).status_code == 404
                assert (await client.get(base)).json()["state"] == "idle"
                assert (await client.post(base+"/start")).status_code == 200
                assert (await client.post(base+"/start")).status_code == 409
                for _ in range(300):
                    state = (await client.get(base)).json()
                    if state["processed"]:
                        break
                    await asyncio.sleep(.05)
                assert state["latest"]["sequence"] % 8 == 0
                assert (await client.post(base+"/pause")).json()["state"] == "paused"
                assert (await client.post(base+"/resume")).status_code == 200
                assert (await client.post(base+"/stop")).json()["state"] == "stopped"
    asyncio.run(check())


def test_invalid_settings():
    with pytest.raises(ValueError):
        Source("WEBCAM", 0, capacity=0)
    with pytest.raises(ValueError):
        Source("RTSP", "https://localhost")
    assert len(load_sources("cameras.example.json")) == 2


def test_pause_during_prediction_invalidates_result():
    from threading import Event
    entered, release = Event(), Event()

    def predict(frame):
        entered.set()
        assert release.wait(5)
        return []

    engine = model()
    engine.predict.side_effect = predict
    capture = Capture(5000, .005)
    stream = Stream(Source("WEBCAM", 0, stride=1), engine, Lock(), opener=lambda: capture)
    stream.start()
    try:
        assert entered.wait(5)
        stream.pause()
        release.set()
        wait(lambda: stream.stats.discarded >= stream.stats.sampled)
        assert stream.latest is None and stream.stats.processed == 0
        stream.pause(False)
        wait(lambda: stream.stats.processed > 0)
        assert engine.smoother.reset.call_count == 2
    finally:
        release.set()
        stream.cancel()
        stream.join()


def test_file_pause_stops_advancing_and_shutdown_wakes_reader():
    capture = Capture(1000, .005)
    stream = Stream(Source("FILE", config.INPUT_VIDEO, stride=1),
                    model(), Lock(), opener=lambda: capture)
    stream.start()
    try:
        wait(lambda: stream.stats.processed > 0)
        stream.pause()
        time.sleep(.03)
        reads = capture.reads
        time.sleep(.03)
        assert capture.reads == reads
    finally:
        stream.cancel()
        stream.join()
    assert capture.closed


def test_failed_camera_does_not_stop_peer(monkeypatch):
    monkeypatch.setattr(cv2, "VideoCapture", lambda index: Capture(0 if index == 1 else 500, .005))
    manager = Streams({"bad": Source("WEBCAM", 1, retries=0),
                       "ok": Source("WEBCAM", 2)}, model, Lock())
    try:
        for alias in ("bad", "ok"):
            manager.control(alias, "start")
        wait(lambda: manager.control("bad", "status")["state"] == "failed")
        wait(lambda: manager.control("ok", "status")["processed"] > 1)
    finally:
        manager.close()
