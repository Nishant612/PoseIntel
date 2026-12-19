# PoseIntel | Phase 10 deployment and documentation

19 December 2026 · Desktop SQ · Windows and Docker Desktop Linux containers

## Scope and acceptance

The deployment runs locally. Hosted CI and an EC2 release remain unverified. Phase 10 stays open pending hosted workflow evidence. The explicit Phase 10 request advances delivery independently of the Phase 9 performance gaps. No Git push, registry publication or paid resources were used.

|Gate|Evidence|
|---|---|
|Container builds|Five local images built with Docker build caching. The first Compose run used the previously built CPU runtime. The default demo build also succeeded with all five images. The backend prunes development dependencies, Next uses standalone output, Python shares worker layers and services run as non-root users.|
|Compose|The base file plus deployment overlay validated. PostgreSQL and Redis passed health checks, the Prisma job exited, and eight long-running containers started. API, dashboard and inference probes were healthy. The consumer, scheduler and worker were checked through a stored prediction.|
|API and models|Nest OpenAPI returned 11 paths and FastAPI returned six. A JPEG from the authorized sample returned one prediction through the separate FastAPI container. A scheduled FILE worker independently produced behavior records via Redis and PostgreSQL.|
|Browser|Live Chrome authenticated through the standalone Next proxy, received nonempty events and displayed the replay camera. Two fixture tests also passed.|
|CI and release|Actionlint passed with the custom runner configuration. Bash syntax and Ruff checks passed. The Testcontainers test-only path passed locally. No hosted run, production credentials or runner were available in this non-Git SQ copy.|
|Documentation|Root README, managed deployment, EC2, rollback, API and stream contracts, schema, Mermaid diagrams, environment template and demo commands included.|

## Run and verify

From SQ with the existing media and checkpoints, Docker Compose and Python 3.10+ installed, run these commands. Stop after trying the dashboard.

~~~sh
python deploy/demo.py build
python deploy/demo.py up
python deploy/demo.py status
# Optional with dashboard npm dependencies and Chrome installed
node dashboard/demo-check.cjs
python deploy/demo.py down
~~~

Open http://127.0.0.1:3301 and use the locally generated DEMO_EMAIL and DEMO_PASSWORD from .phase10/demo.env. Never share this file. The [deployment guide](../DEPLOYMENT.md) covers manual provisioning and troubleshooting.

## Test record

|Local command|Observed result|
|---|---|
|npm.cmd run build in backend|Prisma generation and TypeScript build passed|
|./test-phase7.ps1 -SkipPool|35 Python and 29 Jest tests passed. PostgreSQL and Redis recovered after injected pauses. The pending event committed once.|
|node test/phase9.js --test-only in backend|35 Python tests and 29 Jest tests in six suites passed with disposable PostgreSQL and Redis. This reruns the suites and does not increase the unique count.|
|npm.cmd test in dashboard|Two Chrome fixtures passed at widths 390 and 1366.|
|docker compose config --quiet with the deployment overlay and pool profile|Exit 0|
|actionlint 1.7.7, bash -n and Ruff selected error rules|Passed locally|

The test count is 66 unique automated suite cases plus the separate live browser smoke check. These tests establish functional evidence. Phase 9 remains the performance reference. No new throughput, failover or latency claims are made here.

## Files and decisions

- backend/Dockerfile, backend/.dockerignore and backend/src/main.ts add isolated build stages and an explicit API_HOST override. backend/test/phase9.js adds a test-only option and separate CI coverage output.
- dashboard/Dockerfile, dashboard/.dockerignore and dashboard/next.config.mjs package standalone output with an internal API destination. dashboard/demo-check.cjs exercises Chrome against real services.
- Posture Detection/Dockerfile.worker and its ignore file provide a FastAPI target while retaining the worker default. The source video stays on a read-only mount.
- compose.deploy.yaml, .env.deploy.example, .gitignore and deploy/demo.py add an isolated stack, local credential generation and an end-to-end replay. Existing Phase 7 and 8 commands retain the original Compose file.
- .github/workflows/delivery.yml, .github/actionlint.yaml and deploy/release.sh provide checks and a manual protected-environment release path. Operators must configure the runner and environment approvals.
- README.md and docs cover contracts, deployment, architecture, decisions, progress and this report.

## Issues found and limitations

Fixed a Python file-opener error during first startup and added the custom self-hosted runner label to actionlint. The first restart test timed out because Redis correctly retained the completed file marker. A new run now creates a new FILE camera and checks its own session IDs. The fix leaves prior events and completion markers intact. Two corrected launches separated by a full Compose down both passed. Each observed four new behavior IDs for the new camera in the first matching page. Chrome verified login, events and camera inventory on both launches. The final down removed the demo containers and network and retained the volumes.

The dashboard polls snapshots and previews local files. The worker outbox is ephemeral. The optional host monitoring overlay needs scrape remapping for an all-container installation. Hosted builds require trusted assets and adequate disk space. Dependency deprecation warnings remain. A deployment rebuild can pick up changed base images or Python packages. Database rollback requires an appropriate backup. The AWS guide is a deployment procedure, with no cloud verification.

**Next verification** — run the workflow on an authorized GitHub checkout, review the production environment protections and rehearse rollback in staging. Keep the Phase 9 sustained soak, coverage, recovery and latency work visible.


