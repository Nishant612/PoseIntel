"""Local image inference and trusted camera controls."""
from contextlib import asynccontextmanager
from typing import Literal
import hmac
import asyncio
from pathlib import Path
from time import monotonic
import io
import os
from threading import Lock

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from PIL import Image, UnidentifiedImageError
from PIL.JpegImagePlugin import JpegImageFile
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteError
from starlette.concurrency import run_in_threadpool

from config import LABEL_NAMES
from src.engine import Engine, Settings

from src import telemetry
from src.sources import load_sources
from src.streams import Streams


def shared_engine():
    global engine
    if engine is None:
        engine = Engine.load(Settings(tracking=False))
    return engine


def camera_engine():
    with lock:
        shared = shared_engine()
        return Engine(Settings(), shared.detect, shared.classify)


@asynccontextmanager
async def lifespan(app):
    telemetry.start('inference', 9467)
    path = os.getenv("POSEINTEL_SOURCES")
    sources = load_sources(path) if path else {}
    publisher = None
    if os.getenv("POSEINTEL_BINDINGS"):
        from src.events import start_publisher
        publisher = start_publisher(sources)
    streams = Streams(sources, camera_engine, lock, publisher)
    app.state.streams = streams
    try:
        yield
    finally:
        try:
            await run_in_threadpool(streams.close)
        finally:
            if publisher:
                await run_in_threadpool(publisher.close)


app = FastAPI(title="PoseIntel inference", version="0.4.0", lifespan=lifespan)
header = APIKeyHeader(name="X-Inference-Key", auto_error=False)
lock = Lock()
engine = None
LIMIT = 5 * 1024 * 1024


class Prediction(BaseModel):
    slot: int
    box: list[float]
    label: str
    confidence: float


class Error(BaseModel):
    statusCode: int
    message: str


@app.exception_handler(StarletteError)
async def error(request, exc):
    return JSONResponse({"statusCode": exc.status_code, "message": exc.detail}, exc.status_code)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return await error(request, HTTPException(422, "Invalid request"))


def service_key():
    path = os.getenv("INFERENCE_KEY_FILE")
    if not path:
        return os.getenv("INFERENCE_KEY", "")
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


@app.get("/ready")
def ready():
    if len(service_key()) < 32:
        raise HTTPException(503, "Not ready")
    return {"status": "ready"}


class Admission:
    def __init__(self):
        self.lock = Lock()
        self.start = monotonic()
        self.count = self.active = 0

    def acquire(self):
        with self.lock:
            if monotonic() - self.start >= 60:
                self.start, self.count = monotonic(), 0
            if self.count >= 240 or self.active >= 4:
                return False
            self.count += 1
            self.active += 1
            return True

    def release(self):
        with self.lock:
            self.active -= 1


gate = Admission()


@app.middleware("http")
async def limit(request: Request, call_next):
    if not request.url.path.startswith("/v1/"):
        return await call_next(request)
    if not gate.acquire():
        return await error(request, HTTPException(429, "Request limit reached"))
    try:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        route = request.scope.get("route")
        telemetry.log("audit", method=request.method, route=getattr(route, "path", "unknown"), status=response.status_code)
        return response
    finally:
        gate.release()


app.middleware('http')(telemetry.http)


def authenticate(key: str = Security(header)):
    expected = service_key()
    if len(expected) < 32:
        raise HTTPException(503, "Service key missing")
    if not key or not hmac.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(401, "Invalid service key")


def infer(data: bytes):
    with lock:
        try:
            with JpegImageFile(io.BytesIO(data)) as image:
                if image.width * image.height > 8_000_000:
                    raise HTTPException(413, "Image too large")
                frame = np.asarray(image.convert("RGB"))[:, :, ::-1].copy()
        except (SyntaxError, UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(400, "Invalid JPEG")
        engine = shared_engine()
        engine.smoother.reset()
        try:
            return [Prediction(slot=e.slot, box=e.box.tolist(), label=LABEL_NAMES[e.label],
                               confidence=e.confidence) for e in engine.predict(frame)]
        finally:
            engine.smoother.reset()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/predict", dependencies=[Depends(authenticate)], response_model=list[Prediction],
          responses={i: {"model": Error} for i in (400, 401, 413, 415, 503)},
          openapi_extra={"requestBody": {"required": True, "content": {
              "image/jpeg": {"schema": {"type": "string", "format": "binary"}}}}})
async def predict(request: Request):
    """Submit a JPEG up to 5 MiB and 8 MP. Slots are local to this image."""
    if request.headers.get("content-type") != "image/jpeg":
        raise HTTPException(415, "Expected image/jpeg")
    data = bytearray()
    async def receive():
        async for chunk in request.stream():
            if len(data) + len(chunk) > LIMIT:
                raise HTTPException(413, "Image too large")
            data.extend(chunk)
    try:
        await asyncio.wait_for(receive(), timeout=10)
    except asyncio.TimeoutError:
        raise HTTPException(408, "Upload timeout")
    try:
        return await run_in_threadpool(infer, bytes(data))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Inference unavailable")


def control(request, alias, action):
    try:
        return request.app.state.streams.control(alias, action)
    except KeyError:
        raise HTTPException(404, "Unknown camera alias")
    except TimeoutError:
        raise HTTPException(503, "Shutdown still pending")
    except RuntimeError:
        raise HTTPException(409, "Invalid camera state")
    except Exception:
        raise HTTPException(503, "Camera unavailable")


@app.get("/v1/streams/{alias}", dependencies=[Depends(authenticate)])
def status(request: Request, alias: str):
    """Latest metadata, queue counters and lifecycle state. No video frames."""
    return control(request, alias, "status")


@app.post("/v1/streams/{alias}/{action}", dependencies=[Depends(authenticate)])
def command(request: Request, alias: str, action: Literal["start", "pause", "resume", "stop"]):
    """Control one configured local camera. Start returns before the first frame."""
    return control(request, alias, action)


@app.get("/v1/publisher", dependencies=[Depends(authenticate)])
def publisher_status(request: Request):
    """Local outbox health. No connection details or stored payloads."""
    publisher = request.app.state.streams.publisher
    if publisher is None:
        return {"enabled": False}
    outbox = publisher.outbox
    return {"enabled": True, "pending": outbox.pending(), "error": outbox.error,
            "running": outbox.thread.is_alive()}
