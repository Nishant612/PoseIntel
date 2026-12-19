# Distributed inference | Phase 5

## Where the PostgreSQL link goes

NestJS, Prisma, the scheduler and the event consumer read DATABASE_URL from the process environment. Set it in each backend terminal before running commands. For a hosted PostgreSQL database use the exact connection string and SSL options supplied by the provider. In PowerShell, this example reads a private local file without putting a password into command history.

```powershell
$env:DATABASE_URL = (Get-Content -Raw "$env:LOCALAPPDATA/poseintel-database-url.txt").Trim()
```

Create that private file yourself with only the URL on one line if you choose this option. Never put the link in POSTGRES_PASSWORD, a shared example file, the source mapping, a worker container or a committed file. POSTGRES_PASSWORD is only the local Compose database password. Check the target database before migrations. Use isolated local services for tests.

## Local pool

1. From SQ follow [API setup](API.md) through npm.cmd run migrate. This starts PostgreSQL and Redis with local random passwords. Start NestJS using npm.cmd start. Use the [REST registration example](API.md) to obtain $api and $headers. Create a FILE camera with source north for the sample replay. Use a distinct camera name from any RTSP demo.
2. In the registration terminal, from SQ, configure the pool. The organization and camera IDs come from your authenticated API. The scheduler accepts a comma-separated list of camera UUIDs from one organization. Use a dedicated pool per organization. Avoid running the Phase 4 manual publisher for the same feeds.

```powershell
$org = Invoke-RestMethod "$api/organization" -Headers $headers
$body = @{name="Pool replay $([guid]::NewGuid())"; kind='FILE'; source='north'} | ConvertTo-Json
$cam = Invoke-RestMethod "$api/cameras" -Method Post -Headers $headers -ContentType application/json -Body $body
$env:POSEINTEL_ORG_ID = $org.id
$env:POSEINTEL_CAMERA_IDS = $cam.id
$env:WORKER_CAPACITY = '2'
$env:POSTGRES_PASSWORD = (Get-Content -Raw "$env:LOCALAPPDATA/poseintel-local-db.key").Trim()
$env:REDIS_PASSWORD = (Get-Content -Raw "$env:LOCALAPPDATA/poseintel-local-redis.key").Trim()
$env:DATABASE_URL = "postgresql://pose:$($env:POSTGRES_PASSWORD)@127.0.0.1:55432/pose?schema=public"
$env:REDIS_URL = "redis://:$($env:REDIS_PASSWORD)@127.0.0.1:56379/0"
docker compose --profile pool up -d --build --scale worker=2 worker
```

3. Start the Phase 4 event consumer and scheduler in separate terminals with the same database and Redis environment, or launch both from the configured terminal using the commands below. Keep the terminal open. npm.cmd run pool reports registration, health, utilization, remaining lease time and assignment numbers. A worker may take time to load its model before appearing. One file uses just one worker. To process two feeds, create another FILE camera using south and pass both IDs in POSEINTEL_CAMERA_IDS before starting the scheduler.

```powershell
Set-Location backend
$consumer = Start-Job -ArgumentList (Get-Location).Path,$env:DATABASE_URL,$env:REDIS_URL -ScriptBlock {
  param($cwd,$db,$redis)
  Set-Location $cwd
  $env:DATABASE_URL=$db
  $env:REDIS_URL=$redis
  node dist/consumer.js
}
$scheduler = Start-Job -ArgumentList (Get-Location).Path,$env:DATABASE_URL,$env:REDIS_URL,$env:POSEINTEL_ORG_ID,$env:POSEINTEL_CAMERA_IDS -ScriptBlock {
  param($cwd,$db,$redis,$org,$ids)
  Set-Location $cwd
  $env:DATABASE_URL=$db
  $env:REDIS_URL=$redis
  $env:POSEINTEL_ORG_ID=$org
  $env:POSEINTEL_CAMERA_IDS=$ids
  node dist/scheduler.js
}
npm.cmd run pool
Invoke-RestMethod "$api/events" -Headers $headers
```

Use Receive-Job $scheduler -Keep for diagnostics. To scale without interrupting healthy assignments run docker compose --profile pool up -d --scale worker=3 worker from SQ. To shut down the demo, stop scheduling first with Stop-Job $scheduler, then docker compose --profile pool stop worker from SQ. Let the consumer drain and stop it with Stop-Job $consumer. For normal foreground operation use npm.cmd run schedule and npm.cmd run consume with Ctrl+C. Keep existing database and Redis volumes unless you intentionally want to reset local state.

## Operator controls and limits

- The pool is opt-in. Only explicitly selected database cameras are eligible. Each replica advertises aliases and source kinds. Aliases and kinds must match registered cameras. The default configuration mounts the bundled sample on both aliases. Override WORKER_SOURCES and WORKER_VIDEO_DIR with a private JSON file and video directory. Container paths resolve relative to /app, with samples under /app/data/raw_videos. Never commit feed credentials. The default container has no webcam mapping. A host webcam requires local driver access.
- For a native worker use python -B worker.py from Posture Detection with POSEINTEL_ORG_ID, REDIS_URL, POSEINTEL_SOURCES, WORKER_OUTBOX_DIR and a unique WORKER_SLOT per process. Do not share SQLite files. Redis stream name EVENT_STREAM must match the consumer. Use one standalone Redis instance and a trusted private network. The worker does not use DATABASE_URL.
- WORKER_CAPACITY is the number of concurrent camera pipelines (1â€“8, default 2) sharing one model pair per process. Maximum active capture count is capacity, not a guaranteed frame rate. The scheduling policy prefers the smallest active/capacity ratio. Existing leases remain pinned. A saturated or incompatible pool leaves the camera waiting. New replicas accept waiting work. Each process generates a new boot UUID, so historical Worker rows can be offline.
- Workers heartbeat every 750 ms. Redis expires their registration after 4 s and their per-camera lease after 6 s without renewal. The scheduler reconciles at jittered 400–600 ms intervals after each pass. Running workers renew their own leases even if the scheduler is offline. Reassignment needs a running scheduler and an eligible spare worker. Stop workers as well as the scheduler when retiring a pool. The list of camera IDs controls new grants. It does not revoke active grants.
- A live read failure first follows Phase 3 reconnect rules. A terminal failure releases the lease and temporarily excludes that worker for twice the lease duration. Normal file EOF marks the camera completed in Redis. Create a new inventory camera for another independent replay. A failover before EOF reopens the file from the beginning. Live input reconnects at the current position. No identity, smoothing history, frame offset or in-flight prediction is transferred. An anonymous slot is meaningful only within its current session.
- A recovered process cannot renew or release a replacement's lease. Every managed camera event is checked atomically against the lease and heartbeat at XADD. Rejected stale rows are removed from the local outbox and logged as fenced. Valid entries published before takeover can finish processing later. The consumer verifies the historical session and allocation. A worker crash may lose unsent local metadata. Phase 7 workers use temporary storage that is discarded when the container stops. See [reliability limits](RELIABILITY.md). Keep the consumer running for durable projections.
- The pool does not provide Redis high availability. Loss of lease state or Redis unavailability interrupts processing. A process heartbeat indicates liveness, not camera quality. The scheduler's status command is an operator tool. Phase 2 manual sessions and Phase 3 local controls remain separate.

## Reproduction

Follow [event test setup](EVENTS.md) using an isolated local database with schema=phase2_test, local Redis and POSEINTEL_TEST_REDIS=1. The Python suite includes the lease tests when this flag is set. From backend run npm.cmd run build and npm.cmd test. From Posture Detection run python -B -m pytest -q -p no:cacheprovider and python -B benchmark_batch.py local-batch.json.

The optional two-container exercise uses backend/test/pool-smoke.js. Use a fresh Compose project named poseintelphase5 followed by lowercase letters or digits. Start its postgres and redis services on unused loopback ports, configure the matching test URLs, run migrations and build the worker image. Set POOL_TEST_PROJECT to that exact project and run node test/pool-smoke.js from backend. The script refuses existing worker containers. It launches two replicas, waits for a stored prediction, pauses only its owning replica, waits for a prediction from the replacement session and resumes the old replica. It stops the workers at exit. The elapsed time includes Docker pause, lease expiry, polling, inference and database processing.
