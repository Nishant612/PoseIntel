# Phase 5 report | 18 December 2026

**Distributed inference passed the local two-replica acceptance exercise.** One warmed trial met the aspirational 10-second recovery target. The initial trial exceeded it. No Phase 6 work was performed.

## Implementation

- backend/src/scheduler.ts and backend/package.json provide scheduling and health inspection. Workers advertise supported source aliases and camera kinds. The scheduler preserves existing assignments and selects eligible workers by fraction of capacity in use. A Redis script rechecks liveness, capacity, cooldown, exclusivity and the previous generation before granting a lease.
- backend/prisma/schema.prisma, prisma/migrations/202612180003_allocations/migration.sql and backend/src/projection.ts add a session-linked serial fence and verify managed metadata without breaking manual sessions.
- Posture Detection/worker.py, src/leases.py and src/events.py implement worker registration, heartbeat, lease renewal, guarded release, failure cooldown and atomic ownership checks at Redis Streams publication. The replica reuses the ordered stream processor, outbox and model pair. Each assignment gets fresh smoothing state.
- compose.yaml, Dockerfile.worker and Dockerfile.worker.dockerignore support opt-in CPU replicas without exposing ports or database credentials to workers. The worker image includes the original weights. No retraining or dataset change was performed.
- Tests and measurements are in backend/test/scheduler.test.js, backend/test/pool-smoke.js, Posture Detection/tests/test_leases.py, benchmark_batch.py and docs/phase5-*.json. README, progress, architecture, decisions, API, event, benchmark and distributed inference documentation were updated.

## Run

Follow [DISTRIBUTED.md](../DISTRIBUTED.md) for database configuration, source mapping, test isolation and commands. After setup, run npm.cmd run migrate, npm.cmd run build, npm.cmd run consume and npm.cmd run schedule from backend in the appropriate terminals. From SQ use docker compose --profile pool up -d --build --scale worker=2 worker with the configured organization. Use npm.cmd run pool in backend to inspect workers and assignments.

## Evidence

Tests used a staged copy of Desktop SQ with isolated local PostgreSQL 16 and Redis 7.4 containers, a dedicated phase2_test schema and no hosted database. The host is Windows with a Ryzen 5 5600H and approximately 7.9 GB physical RAM. The Compose workers used Python 3.12 and CPU PyTorch 2.6.0. The host test environment used Python 3.14 and Node 24.

| Gate | Result |
|---|---|
| Prisma and TypeScript | Three migrations deployed, npm.cmd run build passed, Prisma schema diff reported no difference. |
| Python regression | python -B -m pytest -q -p no:cacheprovider with local Redis enabled passed 30/30 in 29.10 s. 39 dependency warnings. An initial synthetic stale event lacked an ID. Corrected the fixture and made rejection logging defensive. |
| Backend regression | npm.cmd test with POSEINTEL_TEST_REDIS=1 passed 19/19 across three suites in 46.618 s. Includes conflicting scheduler attempts, capacity and source matching, affinity, expired membership, cross-tenant filtering, historical allocation validation and existing event tests. |
| Fencing | A stale token could not publish, renew or release the new assignment. An already accepted historical event remained projectable. |
| Scaling and failover | Docker Compose built the CPU image, started two independent model processes and registered both. Pausing the active container forced takeover by a new worker and session. After resumption, the original owner produced zero accepted camera events beyond the takeover boundary in both trials. |
| Model strategy | Models load once per replica. The [pair experiment](../benchmarks/phase5-batch.json) measured 268.43 ms sequential and 225.95 ms batched median per pair over six trials per mode. Runtime batching stays disabled because synchronization delay and temporal effects were not evaluated on live inputs. |

## Recovery measurements

The [two raw trials](../benchmarks/phase5-recovery.json) used a single replay camera, capacity one per worker, 750 ms heartbeat loop, 4 s worker expiry and 6 s lease. The exercise polled roughly every 350 ms plus work time. It measured from issuing Docker pause until PostgreSQL contained a behavior prediction for the replacement session. A paused process simulates lost heartbeats and tests stale resumption. It is different from a physical host failure.

| Run | Fence transition | Time to new assignment | Time to stored prediction |
|---|---|---:|---:|
| Weights loaded only | 9 → 10 | Unmeasured | 17.192 s |
| Predictor warmed before registration, two Torch threads | 11 → 12 | 6.484 s | 8.735 s |

The first attempt exposed standby initialization cost. The revised worker performs a synthetic detector pass before its first heartbeat and caps Torch threads. The repeated experiment also benefited from cached image layers and a different host load. These two runs do not establish a recovery percentile or a guaranteed SLA.

## Limits and recommendation

Failover loses detection-slot history, queued frames and file position. Live streams reopen and files restart. An obsolete local outbox entry can be rejected. Redis is a single coordination dependency. No physical camera, multi-host outage, extended soak or sustained throughput trial was performed. Previous slot identity and CPU limitations still apply. Repeat the recovery experiment on deployment hardware before relying on the timing target. Phase 6 is the next planned phase only upon request.
