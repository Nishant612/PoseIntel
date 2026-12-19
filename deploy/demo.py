"""Local, repeatable Compose smoke test. Requires Python 3.10+ and Docker Desktop."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".phase10" / "demo.env"
URL = "http://127.0.0.1:3301/api"


def request(path, body=None, token=None):
    req = Request(path if path.startswith("http") else URL + path,
                  data=None if body is None else json.dumps(body).encode(),
                  headers={"Content-Type": "application/json"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urlopen(req, timeout=8) as response:
        return json.load(response)


def wait_for(fn, name, seconds=150):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            result = fn()
            if result:
                return result
        except (URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(2)
    raise RuntimeError(name + " timed out. Run python deploy/demo.py status")


def config():
    ENV.parent.mkdir(mode=0o700, exist_ok=True)
    if not ENV.exists():
        data = {key: secrets.token_hex(32) for key in (
            "POSTGRES_PASSWORD", "REDIS_PASSWORD", "JWT_SECRET", "INFERENCE_KEY", "DEMO_PASSWORD")}
        data.update(PG_PORT=56583, REDIS_PORT=56584, WEB_PORT=3301,
                    API_PORT=3300, INFERENCE_PORT=8300, WORKER_CAPACITY=1,
                    DEMO_EMAIL="demo-" + secrets.token_hex(6) + "@example.org")
        with open(ENV, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            for key, value in data.items():
                print(key, value, sep="=", file=f)
    return dict(line.split("=", 1) for line in ENV.read_text().splitlines())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["up", "status", "down", "build"], default="up", nargs="?")
    args = parser.parse_args()
    values = config()
    env = os.environ.copy()
    for key in ("WORKER_VIDEO_DIR", "WORKER_SOURCES", "POSEINTEL_RTSP_HOSTS",
                "POSEINTEL_ORG_ID", "POSEINTEL_CAMERA_IDS", "COMPOSE_PROFILES", "EVENT_STREAM"):
        env.pop(key, None)
    env.update(values, TAG="local")
    def compose(*args):
        subprocess.run(["docker", "compose", "--env-file", str(ENV), "-p", "poseintel-demo",
                        "-f", "compose.yaml", "-f", "compose.deploy.yaml", *args],
                       cwd=ROOT, env=env, check=True)

    if args.action == "down":
        compose("--profile", "pool", "down")
        return
    if args.action == "status":
        compose("--profile", "pool", "ps", "-a")
        return
    if args.action == "build":
        compose("--profile", "pool", "build", "migrate", "api", "dashboard", "worker", "inference")
        return
    compose("up", "-d", "--no-build", "--pull", "missing")
    wait_for(lambda: request("http://127.0.0.1:8300/ready"), "Inference")
    wait_for(lambda: request("http://127.0.0.1:3300/health/ready"), "API")
    credentials = {"email": values["DEMO_EMAIL"], "password": values["DEMO_PASSWORD"]}
    def login():
        try:
            return request("/auth/login", credentials)
        except HTTPError as error:
            if error.code != 401:
                raise
            return request("/auth/register", dict(credentials, organization="PoseIntel Demo"))
    token = wait_for(login, "Dashboard proxy")["accessToken"]
    org = request("/organization", token=token)["id"]
    # Redis preserves completed file assignments. Never clear production lease state.
    name = "Classroom replay " + secrets.token_hex(5)
    camera = request("/cameras", {"name": name, "source": "north", "kind": "FILE"}, token)
    env.update(POSEINTEL_ORG_ID=org, POSEINTEL_CAMERA_IDS=camera["id"])
    def events():
        sessions = {s["id"] for s in request("/sessions", token=token)
                    if s["cameraId"] == camera["id"]}
        if not sessions:
            return set()
        return {row["id"] for row in request("/events", token=token) if row["sessionId"] in sessions}
    compose("--profile", "pool", "up", "-d", "--no-build", "--no-deps", "scheduler", "worker")
    new = wait_for(events, "New stored behavior")
    print("Verified new stored behavior via dashboard proxy.", len(new), "new IDs in latest page.")
    print("Open http://127.0.0.1:3301 and use DEMO_EMAIL and DEMO_PASSWORD in .phase10/demo.env.")


if __name__ == "__main__":
    main()
