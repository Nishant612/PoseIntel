"""Bounded, ordered single-host video processing."""
from collections import deque
from random import uniform
from dataclasses import dataclass, asdict
from threading import Condition, Lock, Thread
from time import monotonic
from typing import Callable

import cv2
import numpy as np

from src import telemetry
from src.sources import Source


@dataclass
class Counters:
    received: int = 0
    sampled: int = 0
    processed: int = 0
    overflow: int = 0
    expired: int = 0
    discarded: int = 0
    reconnects: int = 0
    peak_depth: int = 0


@dataclass(frozen=True)
class Packet:
    sequence: int
    timestamp: float
    generation: int
    image: np.ndarray


class Stream:
    """A single-use camera session. Only its producer accesses the capture."""
    def __init__(self, source: Source, engine, model_lock, *,
                 opener: Callable | None = None, observe: Callable | None = None,
                 notify: Callable | None = None):
        self.source = source
        self.engine = engine
        self.model_lock = model_lock
        self.open = opener or source.open
        self.observe = observe
        self.notify = notify
        self.reported = None
        self.cv = Condition()
        self.queue = deque(maxlen=source.capacity)
        self.stats = Counters()
        self.state = "new"
        self.error = None
        self.latest = None
        self.generation = 0
        self.done = False
        self.stopping = False
        self.paused = False
        self.threads = [Thread(target=self._guard, args=(fn,), daemon=True)
                        for fn in (self._produce, self._consume)]

    def _report(self, state):
        if self.notify and self.reported != state:
            self.notify(state)
            self.reported = state

    def start(self):
        with self.cv:
            if self.state != "new":
                raise RuntimeError("Session already started")
            self._report("opening")
            self.state = "opening"
            for thread in self.threads:
                thread.start()

    def status(self):
        with self.cv:
            return dict(state="paused" if self.paused else self.state, error=self.error,
                        depth=len(self.queue), latest=self.latest, **asdict(self.stats))

    def _flush(self):
        self.stats.discarded += len(self.queue)
        telemetry.count("frame_drops", len(self.queue), "discarded")
        telemetry.count("queue_depth", -len(self.queue))
        self.queue.clear()
        self.generation += 1
        self.latest = None
        self.cv.notify_all()

    def pause(self, paused=True):
        with self.cv:
            if self.done or self.stopping or self.state == "new" or paused == self.paused:
                raise RuntimeError("Invalid pause transition")
            self._report("paused" if paused else self.state)
            self.paused = paused
            self._flush()

    def cancel(self):
        with self.cv:
            if self.state not in ("ended", "failed", "stopped"):
                self.stopping = True
                self.paused = False
                self.state = "stopping"
                self._flush()

    def join(self, timeout=10):
        deadline = monotonic() + timeout
        for thread in self.threads:
            thread.join(max(0, deadline - monotonic()))
            if thread.is_alive():
                raise TimeoutError("Capture or inference still busy")
        with self.cv:
            if self.state == "stopping":
                self.state = "stopped"
                self._report("stopped")

    def _guard(self, fn):
        try:
            fn()
        except Exception as exc:
            with self.cv:
                self.stopping = True
                self.paused = False
                self.state = "failed"
                self.error = type(exc).__name__
                self._flush()
                try:
                    self._report("failed")
                except Exception:
                    self.error = "StatusPersistenceError"

    def _produce(self):
        failures = 0
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.stopping or not self.paused)
                if self.stopping:
                    return
                self.state = "opening"
            capture = None
            try:
                capture = self.open()
                if not capture.isOpened():
                    raise OSError("Cannot open camera")
                period = self.source.period(capture)
                due = monotonic()
                while True:
                    with self.cv:
                        if period:
                            self.cv.wait_for(lambda: self.stopping or self.paused,
                                             max(0, due - monotonic()))
                            self.cv.wait_for(lambda: self.stopping or not self.paused)
                        if self.stopping:
                            return
                        generation = self.generation
                    ok, frame = capture.read()
                    now = monotonic()
                    if not ok:
                        if self.source.kind == "FILE":
                            if not self.stats.received:
                                raise OSError("Empty video")
                            with self.cv:
                                self.done = True
                                self.paused = False
                                if not self.stopping:
                                    self.state = "draining"
                                self.cv.notify_all()
                            return
                        raise OSError("Disconnected")
                    due = max(now, due + period)
                    failures = 0
                    with self.cv:
                        if self.stopping:
                            return
                        self.state = "running"
                        if self.paused or generation != self.generation:
                            continue
                        self._report("running")
                        self.stats.received += 1
                        index = self.stats.received
                        if index % self.source.stride:
                            continue
                        self.stats.sampled += 1
                        if len(self.queue) == self.queue.maxlen:
                            self.stats.overflow += 1
                            telemetry.count("frame_drops", 1, "overflow")
                        else:
                            telemetry.count("queue_depth")
                        self.queue.append(Packet(index, now, generation, frame))
                        self.stats.peak_depth = max(self.stats.peak_depth, len(self.queue))
                        self.cv.notify_all()
            except (OSError, cv2.error):
                with self.cv:
                    if self.stopping:
                        return
                    if self.source.kind == "FILE" or failures >= self.source.retries:
                        raise
                    failures += 1
                    self.stats.reconnects += 1
                    telemetry.count("retries", 1, "camera")
                    self.state = "reconnecting"
                    self._report("reconnecting")
                    self._flush()
            finally:
                if capture is not None:
                    capture.release()
            with self.cv:
                self.cv.wait_for(lambda: self.stopping, uniform(.5, 1) * min(4, 0.25 * 2**(failures-1)))

    def _consume(self):
        generation = -1
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.queue or self.stopping or self.done)
                if self.stopping:
                    return
                if not self.queue:
                    self._report("ended")
                    self.state = "ended"
                    return
            # Leave frames in the bounded deque while another camera owns the model.
            with self.model_lock:
                with self.cv:
                    if self.stopping:
                        return
                    if not self.queue:
                        continue
                    packet = self.queue.popleft()
                    telemetry.count("queue_depth", -1)
                    if (monotonic() - packet.timestamp) * 1000 > self.source.max_age_ms:
                        self.stats.expired += 1
                        telemetry.count("frame_drops", 1, "expired")
                        continue
                if generation != packet.generation:
                    if hasattr(type(self.engine), "reset"):
                        self.engine.reset()
                    else:
                        self.engine.smoother.reset()
                    generation = packet.generation
                estimates, headers = telemetry.predict(self.engine, packet.image)
            with self.cv:
                if packet.generation != self.generation:
                    self.stats.discarded += 1
                    telemetry.count("frame_drops", 1, "discarded")
                    continue
                latency = (monotonic() - packet.timestamp) * 1000
                if telemetry.enabled:
                    telemetry.metrics["frame_seconds"].observe(latency / 1000)
                self.stats.processed += 1
                self.latest = dict(sequence=packet.sequence, latency_ms=round(latency, 3),
                                   estimates=[dict(slot=e.slot, label=int(e.label),
                                                   confidence=float(e.confidence),
                                                   box=e.box.tolist()) for e in estimates])
                if self.observe:
                    with telemetry.span("frame.publish", headers):
                        self.observe(self.latest)


class Streams:
    """Only configured aliases can create sessions. Each start gets fresh state."""
    def __init__(self, sources, make_engine, model_lock, publisher=None):
        self.publisher = publisher
        self.sources = sources
        self.make_engine = make_engine
        self.model_lock = model_lock
        self.sessions = {}
        self.lock = Lock()

    def control(self, alias, action):
        with self.lock:
            if alias not in self.sources:
                raise KeyError(alias)
            stream = self.sessions.get(alias)
            if action == "start":
                if stream and any(t.is_alive() for t in stream.threads):
                    raise RuntimeError("Already active")
                sink = self.publisher
                stream = Stream(
                    self.sources[alias], self.make_engine(), self.model_lock,
                    observe=(lambda result: sink.observe(alias, result)) if sink else None,
                    notify=(lambda state: sink.camera(alias, state)) if sink else None,
                )
                stream.start()
                self.sessions[alias] = stream
            elif not stream:
                if action == "status":
                    return {"state": "idle"}
                raise RuntimeError("Start camera first")
            elif action == "stop":
                stream.cancel()
            elif action in ("pause", "resume"):
                stream.pause(action == "pause")
            elif action != "status":
                raise ValueError("Unknown command")
        if action == "stop":
            stream.join()
        return stream.status()

    def close(self):
        with self.lock:
            streams = list(self.sessions.values())
            for stream in streams:
                stream.cancel()
        for stream in streams:
            stream.join()
