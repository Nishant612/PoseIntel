# Operating PoseIntel

## Repeatable local demonstration

Use the SQ root, Python 3.10+, Docker Compose v2 or newer with Linux containers, and trusted local checkpoints. Confirm that Posture Detection contains yolov8n-pose.pt, models/posture_classifier.pth and data/raw_videos/classroom_video.mp4. Restore any Git LFS objects before building. Allow space for CPU wheels and Next.js build layers. An 8 GB Windows host can experience memory pressure. Close competing workloads or set COMPOSE_PARALLEL_LIMIT=1.

~~~sh
python deploy/demo.py build
python deploy/demo.py up
python deploy/demo.py status
~~~

The script uses the isolated poseintel-demo project. It generates private values in .phase10/demo.env on first use. Keep this directory out of shared folders and backups that lack access controls. Git ignores it. Use an unsynced working copy on shared machines. Never paste this file or unredacted Compose configuration into a ticket.

Open http://127.0.0.1:3301 and sign in with DEMO_EMAIL and DEMO_PASSWORD from that file. Check Cameras for Classroom replay. Look for new estimates in Events and inspect Sessions. The browser polls the API. Previews use local media selected in the browser. Worker frames stay on the worker. The helper requires a previously unseen event ID via the dashboard proxy on each run. To run the additional live browser check after installing dashboard dependencies and Chrome, use node dashboard/demo-check.cjs.

|Local demo endpoint|Use|
|---|---|
|3301|Next.js and /api proxy|
|3300|Nest /docs, /docs-json, /health/live, /health/ready|
|8300|FastAPI /docs, /openapi.json, /health, /ready|
|56583 and 56584|PostgreSQL and Redis on loopback|

Stop with python deploy/demo.py down. This preserves database volumes and credentials. Each up creates a fresh FILE camera because Redis remembers completed files. The test accepts only events from sessions of that camera. Never delete the env file while keeping volumes without a recovery plan. If the host already uses a port, free the conflicting listener or change the corresponding script URLs and ports together. A failed demo can be inspected with the status command and docker compose -p poseintel-demo --env-file .phase10/demo.env -f compose.yaml -f compose.deploy.yaml --profile pool logs --tail 40 api consumer scheduler worker. Redact identifiers before sharing.

## Managed Compose deployment

1. Copy .env.deploy.example to an access-controlled location outside the repository. Generate four independent 32-byte hex secrets. Use a password manager or Python secrets.token_hex(32) per value. URL delimiters in database passwords must be encoded, so use hex. A database initialized with an earlier password requires coordinated rotation. Keep Docker daemon access restricted since process environments are visible to Docker administrators.
2. Use docker compose --env-file /etc/poseintel/production.env -p poseintel -f compose.yaml -f compose.deploy.yaml as the command prefix. Run config --quiet, build and up -d. The migration image executes prisma migrate deploy after PostgreSQL becomes healthy. A failed migration blocks dependent services. Inspect logs migrate and restore or repair the schema before retrying. Readiness tests a database query. FastAPI readiness checks key configuration. A real prediction is a separate test.
3. On a private host, register an administrator and a FILE camera using [API instructions](API.md). In the external env file set POSEINTEL_ORG_ID and POSEINTEL_CAMERA_IDS to the returned organization and camera UUIDs. Set WORKER_SOURCES and WORKER_VIDEO_DIR to stable absolute host paths for the trusted JSON and authorized media. Source aliases must match the camera source. Use [the pool guide](DISTRIBUTED.md) for capacity and lease behavior. Start with one worker and one stream. Append --profile pool build followed by --profile pool up -d --scale worker=1 to the command prefix. Check --profile pool exec scheduler node dist/scheduler.js --status and monitor fresh events. Scale only after measuring drops.
4. Keep the source files independent of checkout cleanup. Bring down the pool explicitly with --profile pool stop scheduler worker before disabling it. Run --profile pool down to stop the whole project. Avoid down -v on persistent data. Use [observability](OBSERVABILITY.md) for the existing host-based telemetry topology. Its host scrape addresses need remapping for container-only deployments. The deployment overlay does not automatically enable telemetry.

## EC2 single-host deployment

Use a dedicated Linux x86-64 EC2 instance in a private subnet with encrypted persistent storage. Choose CPU and memory by replay testing. Keep all Compose ports on loopback. Use an authenticated private tunnel for the dashboard. For shared access terminate TLS at an authenticated reverse proxy on the host, expose only the dashboard, restrict registration, and keep Swagger, FastAPI, Redis and PostgreSQL private. The public registration route can create organizations. Do not put the demo on the internet. Use instance roles scoped to required secrets and backup storage. The service does not upload recordings.

Install Docker Engine, the Compose plugin and Git LFS. Check out a reviewed revision and provision /etc/poseintel/production.env with restricted permissions from your secret manager. Follow the managed setup above. Keep the Compose project name fixed so volumes survive checkout changes. Back up PostgreSQL before migrations, preserve Redis AOF data and test restores on a separate host. Archive configuration and trusted model hashes with the release. A single instance, Redis and database remain failure domains. No multi-AZ availability is implied.

## Delivery and rollback

The [workflow](../.github/workflows/delivery.yml) runs Linux integration and Compose jobs for pushes, pull requests and manual runs. The integration job reuses the Testcontainers suite without the Windows-specific k6 route. The Compose job requires the real clip and both models. Ensure checkout access is authorized before enabling hosted builds. Missing assets should fail validation.

The deploy job requires manual workflow dispatch with deploy selected on main, both test jobs passing, the production environment and a dedicated runner labeled poseintel-production. Configure required reviewers, branch restrictions and runner-group restrictions before attaching any runner. Do not attach a production runner to untrusted workflows or public fork jobs. Prefer an isolated deployment repository for public projects. No registry publication is required. The script builds from the reviewed SHA on the host and tags local images with that SHA. Hosted test images and host rebuilds can differ because base tags and Python dependency ranges float.

For initial provisioning run bash deploy/release.sh "$(git rev-parse HEAD)" on the reviewed checkout. After configuring the tenant, create /etc/poseintel/enable-pool to opt into scheduling on releases. Keep the marker consistent across deployments. Back up first. Validate readiness, login and a new stored event after each release. If startup fails, inspect migration logs. For compatible database changes check out the previous revision and run ROLLBACK=1 bash deploy/release.sh "$(git rev-parse HEAD)" with its local images still present. For incompatible changes stop writers and restore a verified backup with a consistent event-stream recovery point before starting old code. Rollback is manual and may incur downtime. Review base image and dependency updates separately.
