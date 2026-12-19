"""Stand-alone inference worker. Start one process per model replica."""
import json
import os
import signal
from random import uniform
import socket
from pathlib import Path
from threading import Event, Lock
from time import monotonic

import numpy as np
import torch
from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from src import telemetry
from src.engine import Engine, Settings
from src.events import Binding, Outbox, Publisher, Worker
from src.leases import LeaseClient
from src.sources import load_sources
from src.streams import Stream


class Replica:
    def __init__(self, leases, outbox, sources, model):
        self.leases = leases
        self.outbox = outbox
        self.sources = sources
        self.model = model
        self.lock = Lock()
        self.active = {}
        self.online = False

    def lifecycle(self, state):
        self.outbox.enqueue([Worker(orgId=self.leases.org, workerId=self.leases.id, state=state)])

    def launch(self, raw):
        job = json.loads(raw)
        alias = job["alias"]
        binding = Binding(**{k: job[k] for k in ("orgId", "workerId", "sessionId", "cameraId", "fence")})
        sink = Publisher({alias: binding}, self.outbox)
        engine = Engine(Settings(), self.model.detect, self.model.classify)
        stream = Stream(self.sources[alias], engine, self.lock,
                        notify=lambda state: sink.camera(alias, state),
                        observe=lambda result: sink.observe(alias, result))
        stream.start()
        self.active[raw] = stream
        telemetry.log("assigned", fence=job["fence"])

    def cancel_all(self):
        for stream in self.active.values():
            stream.cancel()

    def tick(self):
        owned = set(self.leases.heartbeat())
        if owned and not self.online:
            self.lifecycle("online")
            self.online = True
        for raw, stream in list(self.active.items()):
            if raw not in owned:
                stream.cancel()
            if any(t.is_alive() for t in stream.threads):
                continue
            stream.join()
            if raw in owned:
                if self.outbox.pending():
                    continue
                self.leases.release(raw, stream.state)
                owned.discard(raw)
            del self.active[raw]
        for raw in owned - self.active.keys():
            if len(self.active) < self.leases.capacity:
                self.launch(raw)

    def shutdown(self):
        self.cancel_all()
        for stream in self.active.values():
            stream.join()
        if self.online:
            self.lifecycle("offline")
        deadline = monotonic() + 2
        while self.outbox.pending() and monotonic() < deadline:
            Event().wait(.05)
        for raw in self.active:
            self.leases.release(raw, "stopped")
        self.leases.unregister()


def main():
    telemetry.start("worker", 9468)
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    sources = load_sources(os.environ["POSEINTEL_SOURCES"])
    client = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True,
                            socket_timeout=1, socket_connect_timeout=1, retry=Retry(NoBackoff(), 0))
    leases = LeaseClient(client, os.environ["POSEINTEL_ORG_ID"], int(os.getenv("WORKER_CAPACITY", "2")),
                         {alias: s.kind for alias, s in sources.items()})
    # Do not advertise capacity until model loading succeeds.
    torch.set_num_threads(max(1, int(os.getenv("OMP_NUM_THREADS", "2"))))
    model = Engine.load(Settings())
    # Pay predictor initialization cost before a standby is considered healthy.
    model.predict(np.zeros((850, 478, 3), dtype=np.uint8))
    model.smoother.reset()
    directory = Path(os.environ["WORKER_OUTBOX_DIR"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (os.getenv("WORKER_SLOT", socket.gethostname())+".sqlite")
    outbox = Outbox(path, leases, os.getenv("EVENT_STREAM", "poseintel:v1"))
    replica = Replica(leases, outbox, sources, model)
    outbox.thread.start()
    telemetry.log("ready", workerId=leases.id)
    try:
        reported = 0
        delay = .75
        while not stop.is_set():
            try:
                replica.tick()
                if telemetry.enabled:
                    telemetry.metrics["worker_active"].set(len(replica.active))
                    telemetry.metrics["worker_fenced"].inc(leases.rejected - reported)
                    reported = leases.rejected
                delay = .75
            except RedisError:
                replica.cancel_all()
                delay = min(6, delay * 2)
                telemetry.count("retries", 1, "heartbeat")
                telemetry.log("capture_suspended")
            stop.wait(uniform(.75, delay))
    finally:
        try:
            replica.shutdown()
        finally:
            outbox.close()


if __name__ == "__main__":
    main()
