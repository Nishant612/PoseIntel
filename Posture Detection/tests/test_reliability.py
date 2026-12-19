import asyncio
import json
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest

import service
from src.sources import Source
from src.events import Outbox, Worker, start_publisher


def test_numeric_rtsp_policy(monkeypatch):
    monkeypatch.delenv("POSEINTEL_RTSP_HOSTS", raising=False)
    with pytest.raises(ValueError):
        Source("RTSP", "rtsp://10.1.1.1/live")
    monkeypatch.setenv("POSEINTEL_RTSP_HOSTS", "10.1.1.1,169.254.169.254,0.0.0.0")
    Source("RTSP", "rtsp://10.1.1.1:554/live")
    for target in ("10.1.1.2", "user@10.1.1.1", "localhost", "0.0.0.0",
                   "169.254.169.254", "10.1.1.1:0", "10.1.1.1#ignored"):
        with pytest.raises(ValueError):
            Source("RTSP", "rtsp://" + target + "/live")


def test_storage_disabled_and_tenant_bound(monkeypatch, tmp_path):
    monkeypatch.delenv("POSEINTEL_BINDINGS", raising=False)
    assert start_publisher({}) is None
    path = tmp_path / "bindings.json"
    path.write_text(json.dumps({k: dict(orgId=str(uuid4()), workerId=str(uuid4()),
                                        sessionId=str(uuid4())) for k in ("a", "b")}))
    monkeypatch.setenv("POSEINTEL_BINDINGS", str(path))
    with pytest.raises(ValueError, match="organization"):
        start_publisher({"a": None, "b": None})


def test_outbox_limit_is_atomic(tmp_path):
    store = Outbox(tmp_path / "test.sqlite", Mock(), "stream")
    try:
        store.max_rows = 2
        item = Worker(orgId=uuid4(), workerId=uuid4(), state="online")
        store.enqueue([item])
        with pytest.raises(BufferError):
            store.enqueue([item, item])
        assert store.pending() == 1
    finally:
        store.close()


def test_local_readiness_and_admission(tmp_path, monkeypatch):
    key = tmp_path / "secret"
    monkeypatch.setenv("INFERENCE_KEY_FILE", str(key))
    monkeypatch.setattr(service, "gate", service.Admission())

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app),
                                    base_url="http://test") as client:
            assert (await client.get("/ready")).status_code == 503
            key.write_text("a"*32)
            assert (await client.get("/ready")).status_code == 200
            result = await client.get("/v1/publisher", headers={"X-Inference-Key": "bad"})
            assert result.status_code == 401
            assert result.headers["cache-control"] == "no-store"
            for _ in range(4):
                assert service.gate.acquire()
            assert (await client.post("/v1/predict")).status_code == 429
            assert (await client.get("/health")).status_code == 200
    asyncio.run(check())
