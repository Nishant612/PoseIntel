import asyncio

import cv2
import httpx

import config
import service


def test_contract(monkeypatch):
    key = "a" * 32
    monkeypatch.setenv("INFERENCE_KEY", key)

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app),
                                     base_url="http://test") as client:
            path = "/v1/predict"
            assert (await client.get("/health")).status_code == 200
            assert path in (await client.get("/openapi.json")).json()["paths"]
            assert (await client.post(path)).status_code == 401
            client.headers["X-Inference-Key"] = key
            assert (await client.post(path)).status_code == 415
            client.headers["Content-Type"] = "image/jpeg"
            assert (await client.post(path, content=b"bad")).status_code == 400
            assert (await client.post(path, content=b"x"*(service.LIMIT+1))).status_code == 413
            cap = cv2.VideoCapture(config.INPUT_VIDEO)
            try:
                cap.read()
                ok, frame = cap.read()
                assert ok
            finally:
                cap.release()
            jpeg = cv2.imencode(".jpg", frame)[1].tobytes()
            result = await client.post(path, content=jpeg)
            assert result.status_code == 200
            assert result.json()[0]["label"] in config.LABEL_NAMES.values()
            assert not service.engine.smoother.buffers

    asyncio.run(check())
