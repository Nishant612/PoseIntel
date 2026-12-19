# Phase 4 | event-driven architecture

18 December 2026. **Accepted for the local Phase 4 scope.** No Phase 5 scheduling or leases were added.

## What changed

- compose.yaml, .env.phase4.example and .gitignore configure local Redis 7.4 with AOF, a loopback port and separate credentials. The original local .env.example was left untouched. Never distribute credentials.
- Posture Detection/src/events.py, src/streams.py, service.py and requirements-api.txt add strict typed metadata, source-to-session bindings, transactional local outbox writes, background publishing and authenticated outbox status.
- backend/src/consumer.ts and projection.ts implement the three Redis consumer groups and PostgreSQL projections. package.json and package-lock.json add the consumer command, ioredis and Zod. prisma/schema.prisma and migrations/202612180002_events/migration.sql add the event journal and per-organization behavior totals.
- Posture Detection/tests/test_events.py, tests/publish_sample.py and backend/test/events.test.js cover publishing and end-to-end recovery. README, API, EVENTS, DECISIONS, ARCHITECTURE and PROGRESS document the changes.

## Run

Follow [EVENTS.md](../EVENTS.md) for configuration, bindings, REST calls, retention and recovery. Use docker compose up -d --wait with both local passwords. In backend run npm.cmd ci, npm.cmd run build, npm.cmd run migrate, then separate npm.cmd start and npm.cmd run consume processes. Run the Python service with python -B -m uvicorn service:app from Posture Detection after setting the documented environment. Delivery is opt-in.

## Verification

Tests ran from a staged copy of Desktop SQ on Windows with Python 3.14, redis-py 6.4.0, Node 24, Prisma 6.19, Redis 7.4 and PostgreSQL 16. Integration fixtures used a dedicated Compose project and the isolated phase2_test schema. No external database was used.

| Gate | Evidence |
|---|---|
| Infrastructure and build | Docker Compose configuration validated, both services healthy. TypeScript build and Prisma generation passed. Both migrations deployed. Repeat deploy found no pending migrations and schema comparison reported no difference. |
| Publisher and regression | python -B -m pytest -q -p no:cacheprovider passed 28/28 in 25.54 s with 37 dependency warnings. Covered Pydantic validation, linked alerts, retry, restart and lost reply replay. |
| Groups and recovery | POSEINTEL_TEST_REDIS=1 with npm.cmd test -- --verbose passed 15/15 across two suites in 28.344 s. The tests covered pending recovery after unacknowledged commit, stale owner rejection, retry after injected handler failure, an early alert, bounded dead letters, unread and pending retention, and duplicate prevention. |
| Cross-language integration | A real bundled-clip estimate crossed the FastAPI stream callback, SQLite, Redis and Prisma. Lifecycle and behavior IDs were found in PostgreSQL. All three pending lists and the test dead-letter stream ended empty. |
| Idempotency and validation | Repeated UUIDs left one behavior, one linked alert and one aggregate count in the replay fixture. Changed payloads, tenant mismatches, invalid versions and extra fields were rejected. |
| Outage experiment | Stopped the isolated Redis container. One worker message stayed in SQLite after a timeout. Closed the publisher, restarted Redis and opened the same database in a new publisher. Observed one Redis entry with the original UUID and zero pending local rows. |

## Decisions and limits

The outbox keeps network I/O off camera threads. Live status and bounding boxes stay local. The durable path provides at-least-once processing of retained messages and idempotent PostgreSQL effects. Redis AOF every second leaves an acknowledged-write loss window on host failure. SQLite and Redis backlogs can grow during extended outages. Operators should inspect the dead-letter stream and disk usage. Camera aliases and sessions require explicit mapping. Alerts are per hand-raise estimate. No sustained load, external camera, whole-host crash or physical PostgreSQL outage was tested. Test runtimes are not throughput benchmarks.

Next proposed phase is worker scheduling and failover, subject to a separate request.
