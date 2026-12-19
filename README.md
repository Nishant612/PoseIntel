# PoseIntel

PoseIntel is a camera-to-dashboard posture-analysis application. It combines
YOLOv8-Pose pose estimation and a trained PyTorch posture classifier with an
event-driven backend for camera sessions, worker coordination, storage, and
authenticated dashboards.

PoseIntel produces **visible-posture estimates**. It is not a system for
inferring attention, emotion, intent, mental state, or identity, and outputs
must not be used for disciplinary or high-impact decisions.

## What this repository includes

- A Python/YOLOv8-Pose worker and FastAPI one-image inference service.
- Redis coordination and Redis Streams event delivery.
- PostgreSQL storage and Prisma migrations.
- A NestJS API with tenant/session-scoped records.
- A Next.js dashboard for cameras, sessions, events, and alerts.
- Docker Compose for a repeatable local demo.
- Prometheus, Grafana, and OpenTelemetry observability configuration.
- A legacy local posture-detection workflow and generated training graphs.

Detection slots represent ordered detections and can switch between people.
No raw recording archive is enabled in the distributed system.

## Architecture

```mermaid
flowchart LR
    C[Cameras / local video files] --> W[Python workers]
    W --> P[YOLOv8-Pose]
    P --> F[14-feature extraction]
    F --> M[PyTorch posture classifier]
    M --> W
    W --> R[(Redis leases and Streams)]
    R --> N[Stream consumers]
    N --> PG[(PostgreSQL)]
    PG --> API[NestJS API]
    API --> DASH[Next.js dashboard]
    OBS[Prometheus / Grafana / OpenTelemetry] -. metrics and traces .-> API
    OBS -. metrics and traces .-> W
```

### Processing flow

1. A camera source or approved local video file is sampled by a worker.
2. YOLOv8-Pose detects people and keypoints.
3. The worker extracts 14 normalized features and applies temporal smoothing.
4. Redis coordinates camera ownership and transports metadata.
5. Redis Streams consumers persist events and projections to PostgreSQL.
6. The NestJS API applies tenant and authentication boundaries.
7. The Next.js dashboard displays cameras, sessions, events, and alerts.

The API and worker boundaries and event contracts are documented in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/API.md](docs/API.md), and [docs/CONTRACTS.md](docs/CONTRACTS.md).

## Quick start: Docker demo

### Prerequisites

- Docker Desktop or Docker Engine with Docker Compose v2.
- Linux containers enabled.
- Python 3.10 or newer.
- Trusted model checkpoints and the classroom sample clip described below.
- Enough CPU and memory; an 8 GB host may need competing workloads closed.

The Docker demo does not require a host Node.js or PyTorch installation.

### Required local assets

Confirm that these files exist:

- `Posture Detection/yolov8n-pose.pt`
- `Posture Detection/models/posture_classifier.pth`
- `Posture Detection/data/raw_videos/classroom_video.mp4`

If assets are Git LFS objects, restore them before building.

### Build and run

From the repository root:

```powershell
python deploy/demo.py build
python deploy/demo.py up
```

On the first `up`, the helper creates the private local environment file:

```text
.phase10/demo.env
```

The file is generated with local credentials and ports. It is intentionally
ignored by Git. Do not commit it or paste it into tickets or public logs.

To display Compose status:

```powershell
python deploy/demo.py status
```

Open:

- Dashboard: <http://127.0.0.1:3301>
- API: <http://127.0.0.1:3300>
- API documentation: <http://127.0.0.1:3300/docs>
- FastAPI inference: <http://127.0.0.1:8300/docs>

Sign in using `DEMO_EMAIL` and `DEMO_PASSWORD` from
`.phase10/demo.env`. Open Cameras, Events, and Sessions and run a local replay.

Stop containers while preserving database and Redis volumes:

```powershell
python deploy/demo.py down
```

## Environment configuration

The repeatable demo creates `.phase10/demo.env` automatically. Normal demo users
should not create or edit that file unless they understand the generated
configuration.

Example templates in the repository:

- `.env.deploy.example` for an externally managed Compose deployment.
- `.env.phase4.example` for the event/Redis phase configuration.
- `.env.example` contains legacy/local examples; do not use it as a production
  secret file.

For a managed deployment, copy `.env.deploy.example` to an access-controlled
location outside the repository. Generate independent URL-safe 32-byte secrets,
for example:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Do this separately for `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `JWT_SECRET`, and
`INFERENCE_KEY`. Use hex passwords with Compose rather than database URLs.
Production environment files should not be kept in shared folders or committed.

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for managed Compose and host
deployment instructions.

## Dashboard and results

The dashboard exposes live/polled application results through:

- **Cameras**: configured sources.
- **Events**: stored behavior estimates.
- **Sessions**: processing sessions and status.
- **Alerts**: configured event alerts.

Legacy generated graphs are stored in
[Posture Detection/output/graphs](Posture%20Detection/output/graphs):

- training loss;
- validation accuracy;
- confusion matrix;
- per-class accuracy;
- behavior distribution; and
- combined graphs.

Additional measured trial charts are in [docs/phase9](docs/phase9).
Grafana dashboards can be enabled with the observability Compose overlay;
see [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md).

## Run the legacy local workflow

From the repository root on Windows:

```powershell
Set-Location 'Posture Detection'
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -B -m pytest -q
python -B src/Inference.py --headless --output output/demo.local.mp4
```

Use `--input` for another authorized local file. Use `--stride 1` to process
every frame. Omit `--headless` for a preview and press `Q` to exit.

The legacy default output is `output/output_annotated.mp4`. The example above
writes a separate local MP4 instead.

Only load trusted checkpoints and use footage you are authorized to process.
Keep recordings and private media local.

## Development and verification

The repository contains Python, Jest, Playwright, k6, and Compose checks.
The central test guide is [docs/phase9/README.md](docs/phase9/README.md).

Run the legacy Python suite from `Posture Detection`:

```powershell
python -B -m pytest -q
```

Phase reports and operations guides are under [docs](docs/), including:

- [Phase 10 delivery report](docs/phases/PHASE_10_REPORT.md)
- [Deployment guide](docs/DEPLOYMENT.md)
- [Reliability guide](docs/RELIABILITY.md)
- [Observability guide](docs/OBSERVABILITY.md)
- [Video guide](docs/VIDEO.md)

## Important limitations

- CPU-heavy workloads may drop frames under saturation.
- Worker reassignment may lose tracking history.
- Redis and PostgreSQL remain single-instance failure domains in the local/demo
  topology.
- Cold initialization and host-specific performance should be measured.
- Live webcam, camera, scale, sustained load, and multi-host verification can
  differ from fixture tests.
- Labels describe model estimates for visible posture and must not be presented
  as facts about mental state or intent.

## License

No license file is currently present. Repository ownership/usage terms should be
clarified before redistribution or public deployment.
