"""Durable metadata publishing. SQLite is local to one inference process."""
import json
import os
import sqlite3
from random import uniform
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from config import LABEL_NAMES
from src import telemetry


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Binding(Strict):
    orgId: UUID
    workerId: UUID
    sessionId: UUID
    cameraId: UUID | None = None
    fence: int | None = Field(default=None, gt=0)


class Envelope(Strict):
    traceparent: str | None = Field(default=None, pattern=r"^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")
    v: Literal[1] = 1
    id: UUID = Field(default_factory=uuid4)
    at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    orgId: UUID
    workerId: UUID


class CameraEnvelope(Envelope):
    alias: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")
    sessionId: UUID
    cameraId: UUID | None = None
    fence: int | None = Field(default=None, gt=0)


class Behavior(CameraEnvelope):
    type: Literal["behavior"] = "behavior"
    sequence: int = Field(gt=0)
    trackId: int = Field(ge=0, le=2147483647)
    label: Literal["attentive", "distracted", "hand_raising", "writing"]
    confidence: float = Field(ge=0, le=1)


class Camera(CameraEnvelope):
    type: Literal["camera"] = "camera"
    state: Literal["opening", "running", "paused", "reconnecting", "stopped", "ended", "failed"]


class Worker(Envelope):
    type: Literal["worker"] = "worker"
    state: Literal["online", "offline"]


class Alert(CameraEnvelope):
    type: Literal["alert"] = "alert"
    behaviorId: UUID
    message: str = Field(min_length=1, max_length=500)


class Outbox:
    def __init__(self, path, redis, key):
        self.redis, self.key = redis, key
        self.lock = Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS pending (n INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        telemetry.count("outbox_pending", self.pending())
        self.max_rows = 10000
        self.deadline = None
        self.stop = Event()
        self.wake = Event()
        self.thread = Thread(target=self._publish, daemon=True)
        self.error = None

    def enqueue(self, messages):
        if not messages:
            return
        rows = [(m.model_dump_json(exclude_none=True),) for m in messages]
        with self.lock, self.db:
            if self.db.execute("SELECT count(*) FROM pending").fetchone()[0] + len(rows) > self.max_rows:
                raise BufferError("Outbox full")
            self.db.executemany("INSERT INTO pending(body) VALUES (?)", rows)
        telemetry.count("outbox_pending", len(rows))
        self.wake.set()

    def pending(self):
        with self.lock:
            return self.db.execute("SELECT count(*) FROM pending").fetchone()[0]

    def send_one(self):
        with self.lock:
            row = self.db.execute("SELECT n,body FROM pending ORDER BY n LIMIT 1").fetchone()
        if not row:
            return False
        # A crash after XADD can replay this same UUID. The DB absorbs the duplicate.
        self.redis.xadd(self.key, {"body": row[1]})
        with self.lock, self.db:
            self.db.execute("DELETE FROM pending WHERE n=?", (row[0],))
        telemetry.count("outbox_pending", -1)
        return True

    def _publish(self):
        delay = .1
        while self.deadline is None or monotonic() < self.deadline:
            sent = False
            self.wake.clear()
            try:
                sent = self.send_one()
                self.error = None
                delay = .1
                if not sent:
                    if self.stop.is_set():
                        return
                    self.wake.wait(1)
            except (RedisError, sqlite3.Error) as exc:
                telemetry.count("retries", 1, "outbox")
                self.error = type(exc).__name__
                if self.stop.wait(uniform(delay / 2, delay)):
                    return
                delay = min(5, delay * 2)
            if self.stop.is_set() and not sent:
                return

    def close(self):
        self.deadline = monotonic() + 1
        self.stop.set()
        self.wake.set()
        if self.thread.is_alive():
            self.thread.join(5)
        if self.thread.is_alive():
            raise TimeoutError("Publisher still draining")
        self.redis.close()
        telemetry.count("outbox_pending", -self.pending())
        self.db.close()


class Publisher:
    def __init__(self, bindings, outbox):
        self.bindings = bindings
        self.outbox = outbox

    def workers(self, state):
        pairs = {(b.orgId, b.workerId) for b in self.bindings.values()}
        self.outbox.enqueue([Worker(orgId=o, workerId=w, state=state) for o, w in pairs])

    def camera(self, alias, state):
        binding = self.bindings[alias]
        self.outbox.enqueue([Camera(**binding.model_dump(), alias=alias, state=state)])

    def observe(self, alias, result):
        base = dict(**self.bindings[alias].model_dump(), alias=alias, **telemetry.carrier())
        batch = []
        for estimate in result["estimates"]:
            item = Behavior(**base, sequence=result["sequence"], trackId=estimate["slot"],
                            label=LABEL_NAMES[estimate["label"]], confidence=estimate["confidence"])
            batch.append(item)
            if item.label == "hand_raising":
                batch.append(Alert(**base, behaviorId=item.id, message="Hand raise estimated"))
        self.outbox.enqueue(batch)

    def close(self):
        try:
            self.workers("offline")
        finally:
            self.outbox.close()


def start_publisher(sources):
    path = os.getenv("POSEINTEL_BINDINGS")
    if not path:
        return None
    bindings = TypeAdapter(dict[str, Binding]).validate_python(
        json.loads(Path(path).read_text(encoding="utf-8-sig")))
    if not bindings or set(bindings) != set(sources):
        raise ValueError("Supply one binding per configured alias")
    if len({b.orgId for b in bindings.values()}) != 1:
        raise ValueError("Only one organization per publisher")
    if len({b.sessionId for b in bindings.values()}) != len(bindings):
        raise ValueError("Session IDs must be unique per alias")
    client = Redis.from_url(os.environ["REDIS_URL"], socket_timeout=2, socket_connect_timeout=2,
                            retry=Retry(NoBackoff(), 0))
    outbox = Outbox(os.environ["POSEINTEL_OUTBOX"], client, os.getenv("EVENT_STREAM", "poseintel:v1"))
    publisher = Publisher(bindings, outbox)
    publisher.workers("online")
    outbox.thread.start()
    return publisher
