# Phase 7 | Reliability and security

**Status** Implemented and exercised on one Windows host with Docker Desktop Linux containers. The local Phase 7 harness exited successfully. Phase 8 was not started. See the [runbook](../RELIABILITY.md) and [acceptance gates](../IMPLEMENTATION_PLAN.md).

## Evidence

The final run used test-phase7.ps1, a unique Compose project, PostgreSQL 16, Redis 7.4, schema phase2_test and two CPU inference workers. Test containers, network and volumes were removed. No retention action was applied to existing user data.

| Check | Observed result |
| --- | --- |
| Backend | npm.cmd ci and npm.cmd run build succeeded. Final TypeScript changes compiled with tsc. Three existing migrations applied to the empty test schema. |
| Python | From Posture Detection, python -B -m pytest -q --disable-warnings passed 34 tests in 18.26 s, with 42 warnings and no skips. Redis tests enabled. |
| Backend tests | npm.cmd test -- --silent passed 25 tests in four suites in 33.628 s. Included the Python sample producer, Prisma, Redis, Supertest and scheduler. |
| Camera failure | Simulated capture failures exercised reconnect, exhaustion, interruption, resource release and peer isolation. The local RTSP fixture and real sample file passed. |
| PostgreSQL pause | Readiness returned 503 while liveness stayed available. Concurrent projection failed with P2028. The combined failure check took 5,041 ms. One pending entry remained with zero dead letters at a delivery budget of one. After resume, readiness returned 200 and reclaim committed one journal record with zero pending. |
| Redis pause | GET timed out after 3,005 ms. The same client read the retained test value after resume. The Python suite separately exercised a lost reply and outbox recovery. |
| Worker pause | Two replicas registered. Docker pause took 157 ms. A replacement assignment was observed after 5,831 ms. Time to a stored replacement prediction was 7,291 ms from pause initiation. Fence increased from 5 to 6. No old-owner messages appeared after the first replacement event. The stream had zero dead letters. |
| Resources | Docker inspection asserted two CPUs, 3 GiB memory, 256 PIDs and a read-only root filesystem on each worker. Tests checked FastAPI admission and atomic outbox overflow. |
| Controls | Tests covered jitter bounds, open and single-probe circuit recovery, login throttling, audit password exclusion, key-file precedence, readiness, RTSP destination rejection, tenant foreign keys, foreign lease rejection, session-scoped slot tokens, disabled publication without bindings, retention preview, tenant-specific deletion and replay suppression. |

## Corrections and limits

- Docker Desktop was initially stopped. It was started for this run. A malformed Compose dependency block was corrected before the test services launched.
- The full Compose worker rebuild was canceled during layer export. The tested phase7 image used the existing local poseintel-runtime:phase5 CPU base and the worker stage with the updated sources, model files and entry point. A fresh dependency build was not verified. Python used the temporary redis 6.4.0 client from the earlier run. npm emitted deprecation and install-script warnings.
- The first Redis test expected the word timeout and received Command timed out. The assertion was corrected. An expanded outage-only run and the complete run passed. The earlier outage-only run measured 5,072 ms for PostgreSQL and 3,010 ms for Redis.
- The worker measurement is one local trial. It cannot establish a recovery guarantee. No physical webcam disconnect, real external RTSP camera, multi-host failover, sustained resource exhaustion or permanent volume loss was tested. PostgreSQL and Redis remain single instances. Native camera and inference calls may stall outside HTTP timeouts.
- The operational APIs remain loopback services. Rate limits and breakers are process-local. Audit messages require operator-managed collection and rotation. RTSP configuration validation cannot replace network-level egress restrictions. The trusted Redis and Docker boundary remains important.
- Automatic media recording remains disabled. Explicit bindings or pool activation enable metadata publication. Worker temporary storage can lose unsent messages. Retention is operator-triggered and preserves aggregate counts and minimal journal tombstones. Detection slot tokens do not provide person tracking or an anonymity guarantee. No mental-state conclusions are derived.
