"""Cross-language integration fixture invoked by backend/test/events.test.js."""
import asyncio
import json
import os
import tempfile
from pathlib import Path

import httpx
import service


async def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = root / "binding.json"
        path.write_text(json.dumps({"north": json.loads(os.environ["TEST_BINDING"])}))
        cameras = root / "sources.json"
        cameras.write_text(json.dumps({"north": {"kind":"FILE", "target":str(
            Path("data/raw_videos/classroom_video.mp4").resolve()), "stride":2}}))
        os.environ.update(POSEINTEL_BINDINGS=str(path), POSEINTEL_OUTBOX=str(root/"queue.db"),
                          POSEINTEL_SOURCES=str(cameras), INFERENCE_KEY="x"*32)
        async with service.lifespan(service.app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app),
                                         base_url="http://test",headers={"X-Inference-Key":"x"*32}) as c:
                status = (await c.get("/v1/publisher")).json()
                assert status["enabled"] and status["running"]
                endpoint = "/v1/streams/north"
                (await c.post(endpoint+"/start")).raise_for_status()
                for _ in range(300):
                    response = (await c.get(endpoint)).json()
                    if response.get("latest") and response["latest"]["estimates"]:
                        break
                    await asyncio.sleep(.05)
                else:
                    raise AssertionError("No real prediction received")
                (await c.post(endpoint+"/stop")).raise_for_status()


if __name__ == "__main__":
    asyncio.run(main())
