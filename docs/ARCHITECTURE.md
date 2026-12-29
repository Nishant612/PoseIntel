# Service boundaries

## Phase 1 | local

Previously src/Inference.py owned the entire synchronous loop. It now owns file I/O, sampling, display and cleanup. Settings takes defaults from config.py. Engine accepts a detector and classifier and owns one smoother per ordered video. Training and inference share one model definition.

```mermaid
flowchart LR
  A[OpenCV] --> B[Stride]
  B --> C[YoloPose]
  C --> D[Keypoints mask]
  D --> E[FeatureExtraction]
  E --> F[Classifier]
  F --> G[Slot vote]
  G --> H[Visualization]
  H --> I[MP4 and optional preview]
```

```mermaid
sequenceDiagram
  participant R as Runner
  participant E as Engine
  participant P as Pose model
  participant M as MLP
  R->>E: Sampled BGR frame
  E->>P: Detect
  P-->>E: Boxes and masked points
  loop Each usable pose
    E->>M: 14 features
    M-->>E: Class and score
    E->>E: Filter then update slot history
  end
  E-->>R: Estimates
  R->>R: Annotate and encode
```

## Proposed | phases 2–10

```mermaid
flowchart LR
  A[Camera adapters] --> B[Bounded local buffers]
  B --> C[Python workers and FastAPI]
  D[Redis leases] --> C
  C -->|Metadata| E[Redis Streams]
  E --> F[Storage analytics alerts]
  F --> G[PostgreSQL]
  G --> H[NestJS and Prisma]
  H -->|REST and WebSocket| I[Next.js]
  C -. optional recording .-> J[MinIO or S3]
```

Keep each camera on one worker. Expiring leases and fencing reject stale owners. Reassignment starts fresh history. Use unique event IDs for replay, tenant checks at the API and storage boundaries, and ephemeral previews outside durable streams. Monitor with Prometheus, Grafana and OpenTelemetry.

## Phase 2 | local services

```mermaid
flowchart LR
 Client -->|JWT| Nest[NestJS on loopback]
 Nest --> Prisma --> PG[(Compose PostgreSQL)]
 Local[Trusted local caller] -->|Service key and JPEG| FastAPI
 FastAPI --> Engine[Existing Engine]
```

NestJS is the database boundary. A signed user ID resolves to a current role and organization on every authenticated request. Organization owns users, cameras and workers. A session references a camera and worker through pairs of organization ID and record ID. BehaviorEvent references Session and Alert references BehaviorEvent the same way. These foreign keys reject links that cross organizations. The migration enforces capacity, score range and session time ordering. Prisma shares a five-connection pool with a five-second wait timeout per API process.

FastAPI exposes stateless single-image estimation independently of NestJS. It does not fetch URLs, consume live camera streams, or write records. See [API contracts](API.md).

## Phase 3 | concurrent local processing

Each operator-approved alias owns a capture thread, a bounded deque and one ordered consumer. Only the capture thread opens, reads and releases its handle. Condition variables wake consumers and interrupt backoff. Frame timestamps use a monotonic clock. No frames cross process boundaries.

```mermaid
flowchart LR
 A[Camera A] --> QA[Bounded deque A] --> EA[Engine A]
 B[Camera B] --> QB[Bounded deque B] --> EB[Engine B]
 EA --> M[Locked shared predictor]
 EB --> M
 EA --> VA[Votes and latest A]
 EB --> VB[Votes and latest B]
```

The model lock is acquired before dequeue so stale frames can still be evicted while waiting. Each session tracks a generation. Results from an obsolete generation are discarded. Pause, resume and reconnect invalidate history. A read failure on live input triggers bounded reopen attempts. A file reaching EOF drains its queue. Service shutdown signals every camera before joining. [Runbook](VIDEO.md).

## Phase 4 | event delivery

```mermaid
sequenceDiagram
  participant C as Camera session
  participant O as SQLite outbox
  participant R as Redis Streams
  participant G as Group consumer
  participant P as PostgreSQL
  C->>O: Commit versioned observations and alerts
  O->>R: XADD metadata with stable UUID
  R-->>O: Entry ID permits local deletion
  G->>R: XREADGROUP or XAUTOCLAIM
  R-->>G: Pending entry
  G->>P: Transactional journal and projection
  alt Commit or identical replay
    G->>R: Owner-checked XACK
  else Failed delivery
    G->>R: Leave pending or atomically quarantine and ACK
  end
```

The Python producer accepts trusted local bindings. Cameras, workers and sessions are still managed manually through NestJS. The Node consumer shares the backend Prisma client definition and runs separately from HTTP requests. Storage, analytics and alerts are logical groups within one consumer command. See [EVENTS.md](EVENTS.md) for the contract. Redis carries metadata only. Live status polling remains independent of durable consumption.

## Phase 5 | distributed inference

```mermaid
sequenceDiagram
  participant N as Scheduler
  participant D as PostgreSQL
  participant R as Redis
  participant A as Worker A
  participant B as Worker B
  A->>R: Register after model load and heartbeat
  B->>R: Advertise compatible sources and capacity
  N->>D: Register workers and allocate a fenced session
  N->>R: Atomic capacity check and expiring grant
  A->>R: Renew exact assignment and append checked metadata
  Note over A,R: Worker A stalls and lease expires
  N->>D: Allocate a new session with higher fence
  N->>R: Grant camera to worker B
  B->>R: Reopen source and publish with new fence
  A->>R: Attempt obsolete write
  R-->>A: Reject old fence
```

The scheduler command shares the Prisma model with NestJS. It considers only an explicit organization and camera allowlist. For a compatible worker, PostgreSQL generates a serial Allocation.fence tied uniquely to a Session. Redis decides admission atomically, including worker capacity, camera exclusion, prior generation and temporary failure backoff. A losing scheduler closes its candidate session. Later passes end orphaned managed sessions after the lease interval. Concurrent attempts can leave short-lived candidate sessions and gaps in the sequence.

The CPU worker reuses the Phase 3 Stream class for ordered capture and per-session votes and the Phase 4 Publisher and Outbox for local spooling. A Redis script compares organization, worker, camera, source alias, session and fence before XADD. This is the ownership boundary. The event consumer validates the recorded assignment rather than the current lease, preserving accepted history across takeover. Service connections, health inspection, scaling commands and failure limits are in [DISTRIBUTED.md](DISTRIBUTED.md).

## Phase 6 | Browser dashboard

The loopback Next.js server proxies same-origin REST calls to Nest. A memory-only bearer token scopes requests through the existing tenant boundary. The browser polls complete snapshots, retains the last good data on failure and clears the session on unauthorized responses. Local video object URLs are revoked on replacement or unmount. See the [runbook](../dashboard/README.md).

## Phase 7 | Failure boundaries

Nest admits requests before authentication and uses the existing JWT, role and tenant lookup. Readiness queries PostgreSQL independently of liveness. Dependency breakers limit identity, projection, scheduler and readiness retries. Redis still owns lease fencing and pending deliveries. A database timeout leaves the message pending for reclaim. Journal tombstones suppress already-purged replay. FastAPI limits concurrent requests and validates operator-configured source destinations. Workers validate ownership on renewal and publication. [Operational controls and limits](RELIABILITY.md).

## Phase 8 | Local observability

The [optional monitoring overlay](OBSERVABILITY.md) provisions two Grafana dashboards and Prometheus and Jaeger data sources. Prometheus scrapes four dedicated host listeners and discovers worker replicas through Compose DNS. Nest records HTTP and Prisma durations. The scheduler measures owner transitions. The consumer samples stream lag and pending counts separately from delivery. Python measures queues, drops and inference. A W3C traceparent connects prediction and publication spans to consumer spans across Redis. OTLP export goes directly to local Jaeger. Operator metrics aggregate across tenants without raw frames or identity labels. Application audit and diagnostic logs remain on local stdout.

## Phase 10 | Compose deployment

~~~mermaid
flowchart LR
  Browser -->|poll /api| Next[Next.js]
  Next -->|JWT /v1| API[NestJS]
  API --> PG[(PostgreSQL)]
  Migrate[Prisma migrate deploy] --> PG
  Scheduler --> PG
  Scheduler -->|allocation and capacity| Redis[(Redis)]
  Media[Local media or trusted camera] --> Worker
  Worker -->|heartbeat and fenced metadata| Redis
  Redis -->|three consumer groups| Consumer
  Consumer --> PG
  Operator -->|JPEG and service key| FastAPI
~~~

~~~mermaid
sequenceDiagram
  participant S as Scheduler
  participant P as PostgreSQL
  participant R as Redis
  participant W as Worker
  participant C as Consumer
  participant B as Dashboard
  S->>P: Create session and allocation fence
  S->>R: Admit assignment if capacity is available
  W->>R: Heartbeat and renew lease
  W->>W: Sample, bound queue and infer in order
  W->>R: Validate fence and append metadata atomically
  C->>R: Read or reclaim pending event
  C->>P: Commit idempotent projection
  C->>R: Acknowledge after commit
  B->>P: Read tenant snapshot via Next and Nest
  Note over W,R: Expired owner cannot append using the old fence
~~~

One backend image has three runtime commands. A separate migration target keeps the Prisma CLI out of running servers. The Next standalone image builds its internal proxy destination into the rewrite. The Python worker and FastAPI share the model layers. FastAPI is independent of the scheduled inference path. The demo runs without object storage. Redis holds metadata and leases, while local files remain read-only inputs. The worker outbox is temporary in this deployment and can be lost on container removal. See [contracts](CONTRACTS.md) and [deployment](DEPLOYMENT.md).


## Phase 12 | Ordered tracking

Each video engine owns ByteTrack and its vote buffers. Shared YOLO inference supplies boxes and poses. Video slots now represent session-local track IDs. Reconnects reset both histories. Single-image requests keep frame-local slots. See the [Phase 12 report](phases/PHASE_12_REPORT.md).

## Phase 13 | Visibility and smoothing

Tracked video uses per-session PoseFilter histories after ByteTrack. Weighted joint visibility gates coordinate filtering, probability averaging and label confirmation. Abstentions preserve the event schema by omitting low-evidence outputs. [Comparison and rollback](phases/PHASE_13_REPORT.md).

## Phase 18 | Optional batched preview

The preview samples the latest frame per camera, groups compatible letterbox shapes for the ONNX pose graph, runs independent ByteTrack sessions and batches eligible person crops for Phase 17 classification. Reconnects reset track, sampling and feature history per source. The preview never publishes to production. See [Phase 18](phases/PHASE_18_REPORT.md).

## Phase 19 | Optional DirectML path

The isolated preview caches fixed-shape DirectML sessions for pose and visual encoding. Temporal inference stays on CPU. The original Phase 18 classifier remains the default. The alternative recovery graph is opt-in. See [benchmarks](phases/PHASE_19_REPORT.md).
## Phase 20 mobile experiment

The optional phase20_runtime.Mobile worker uses the Phase 18 detector, SQ tracking and occlusion filters, a 32×32 RGB and pose ONNX classifier and per-track smoothing. The standalone phase20_web preview uses local WASM with single-frame predictions. Neither path writes events or changes service defaults. See [Phase 20](phases/PHASE_20_REPORT.md).

## Phase 21 optional classifier

Engine.load with phase21=True reuses YOLO and session tracking with a distinct six-label classifier and per-track probability smoothing. Local analyzer and webcam support --phase21. Default API labels remain unchanged. [Measurements and deployment](phases/PHASE_21_REPORT.md).

## Phase 22 website posture preview

Video library links to /posture/index.html in dashboard/public. The local browser runs YOLO plus Phase 20 and 21 heads without sending frames to the service. [Comparison](phases/PHASE_22_REPORT.md).
