# Phase 2 report | 18 December 2026

**Accepted for backend and database foundation.** The host APIs use a Compose PostgreSQL instance and the original Python checkpoints. No later phase was started.

## Changes and decisions

- backend/src contains auth.ts, db.ts, dto.ts, resources.ts, contracts.ts and main.ts. These implement JWTs, role and organization checks, Prisma pooling, DTO validation, REST controllers, error handling and OpenAPI.
- backend/prisma contains schema.prisma, the migration lock and 202612180001_foundation/migration.sql. Composite keys enforce tenant ownership along the camera, worker, session, event and alert chain. A registration transaction rolls back both records on conflict.
- backend/package.json, package-lock.json, tsconfig.json and test/api.test.js support builds and Jest/Supertest. compose.yaml, .env.example and .gitignore configure local PostgreSQL and exclude secrets.
- Posture Detection/service.py, requirements-api.txt, requirements-dev.txt and tests/test_service.py expose and test single-JPEG predictions. The shared engine is serialized and its smoothing history cleared between calls. Existing weights and training data were preserved.
- README, API, architecture, decisions and progress documents describe both APIs and their limits.

## Reproduce

Follow [API.md](../API.md) to set local secrets and database URLs. Run docker compose up -d --wait at the root. In backend run npm.cmd ci, npm.cmd run build, npm.cmd run migrate and npm.cmd start. Use schema=phase2_test for test migrations and npm.cmd test. In Posture Detection run python -B -m pytest -q and python -B -m uvicorn service:app.

## Evidence

| Gate | Actual result |
|---|---|
| Local infrastructure | Compose config validated. postgres:16-alpine became healthy under project poseintelphase2. Host APIs tested with Node 24.19.0 and Python 3.14.7. |
| Schema | Prisma 6.19.0 deployed one migration into phase2_test. Repeat deploy reported no pending migrations. Prisma migrate diff returned no difference for supported schema features. |
| Build and API | Prisma client generation and TypeScript compilation passed twice. Jest/Supertest passed 7/7 in 9.324 s, then 7/7 in 8.738 s. |
| Access and persistence | Tests checked OpenAPI, JWT expiry and invalid signatures, viewer restrictions, credential handling, rollback, tenant-scoped camera CRUD, validation, errors, filtering, pagination, protected references and session history. |
| Pool and indexes | Fifteen concurrent PostgreSQL reads used more than one and at most five backend PIDs. Verified the composite camera listing index in pg_indexes. |
| FastAPI and regression | 12/12 pytest tests passed in 22.29 s with 14 dependency warnings. Exercised OpenAPI, service key, invalid and oversized inputs, a real JPEG prediction, history reset and the Phase 1 suite. |

The first malformed JPEG test surfaced an Ultralytics image-open fallback for HEIF. The endpoint now uses the JPEG-specific decoder. A test checking label keys instead of values was corrected. The initial sandboxed migration could not connect. Running with local Docker access succeeded.

## Limits and next step

The local service tests used Supertest and HTTPX ASGI transport. No external deployment, clean-machine install, sustained load, coverage measurement or new performance benchmark was performed. npm reported deprecated transitive glob packages and Python reported FastAPI/Starlette deprecations. Use the lockfile and review dependencies before deployment. The service key identifies a trusted local caller. No multi-tenant public inference gateway is exposed. Camera aliases and worker records are inventory only.

Phase 3 is the next proposed step. Stop here pending a separate request.
