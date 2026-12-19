# Phase 4 | Redis Streams runbook

The existing local camera service publishes versioned metadata when POSEINTEL_BINDINGS is set. Leave it unset for the previous local-only behavior. Live boxes, queue depth, the latest preview metadata and frames never enter the event stream. A one-off POST /v1/predict remains stateless.

## Run locally

1. From SQ follow [API setup](API.md) with Docker Desktop and Node 24. Use the updated Redis and PostgreSQL password steps. Run npm.cmd ci, npm.cmd run build and npm.cmd run migrate in backend. Start NestJS. The Compose services bind to loopback. Do not use remote credentials. The blank template is .env.phase4.example.
2. In another PowerShell window from SQ load the same local keys, then run the consumer. Use the same stream name for Python and Node. These commands assume the default ports.

```powershell
$pg = (Get-Content -Raw "$env:LOCALAPPDATA/poseintel-local-db.key").Trim()
$rd = (Get-Content -Raw "$env:LOCALAPPDATA/poseintel-local-redis.key").Trim()
$env:DATABASE_URL = "postgresql://pose:$pg@127.0.0.1:55432/pose?schema=public"
$env:REDIS_URL = "redis://:$rd@127.0.0.1:56379/0"
Set-Location backend
npm.cmd run consume
```

3. In a new terminal from SQ use an authorized account. The script below assumes the [registration example](API.md) has set $api and $headers in that terminal and created a camera whose source is north. Use a new session for each logical video run. The script creates the worker inventory record and session through existing REST endpoints. No worker assignment runs in the background.

```powershell
$org = Invoke-RestMethod "$api/organization" -Headers $headers
$cam = Invoke-RestMethod "$api/cameras?q=North" -Headers $headers | ForEach-Object { $_ } | Where-Object source -eq north | Select-Object -First 1
if (!$cam) { throw 'Register camera source north first' }
$worker = Invoke-RestMethod "$api/workers" -Method Post -Headers $headers -ContentType application/json -Body (@{name="local-$([guid]::NewGuid())"; capacity=1} | ConvertTo-Json)
$session = Invoke-RestMethod "$api/sessions" -Method Post -Headers $headers -ContentType application/json -Body (@{cameraId=$cam.id;workerId=$worker.id} | ConvertTo-Json)
Set-Location 'Posture Detection'
python -m pip install -r requirements-dev.txt
$env:POSEINTEL_BINDINGS = "$env:LOCALAPPDATA/poseintel-binding.json"
$env:POSEINTEL_SOURCES = "$env:LOCALAPPDATA/poseintel-camera.json"
$env:POSEINTEL_OUTBOX = "$env:LOCALAPPDATA/poseintel-outbox.sqlite"
@{north=@{orgId=$org.id;workerId=$worker.id;sessionId=$session.id}} | ConvertTo-Json | Set-Content -Encoding utf8 $env:POSEINTEL_BINDINGS
@{north=@{kind='FILE';target=(Resolve-Path data/raw_videos/classroom_video.mp4).Path;stride=8;capacity=1}} | ConvertTo-Json | Set-Content -Encoding utf8 $env:POSEINTEL_SOURCES
$rd = (Get-Content -Raw "$env:LOCALAPPDATA/poseintel-local-redis.key").Trim()
$env:REDIS_URL = "redis://:$rd@127.0.0.1:56379/0"
$env:INFERENCE_KEY = node -p "require('crypto').randomBytes(32).toString('hex')"
$streamHeaders = @{'X-Inference-Key'=$env:INFERENCE_KEY}
$base = 'http://127.0.0.1:8000/v1'
$job = Start-Job -ArgumentList (Get-Location).Path,(Get-Command python).Source,$env:POSEINTEL_BINDINGS,$env:POSEINTEL_SOURCES,$env:POSEINTEL_OUTBOX,$env:REDIS_URL,$env:INFERENCE_KEY -ScriptBlock {
  param($cwd,$exe,$bindings,$sources,$outbox,$redis,$key)
  Set-Location $cwd
  $env:POSEINTEL_BINDINGS=$bindings
  $env:POSEINTEL_SOURCES=$sources
  $env:POSEINTEL_OUTBOX=$outbox
  $env:REDIS_URL=$redis
  $env:INFERENCE_KEY=$key
  & $exe -B -m uvicorn service:app --host 127.0.0.1 --port 8000
}
```

4. Once GET /health succeeds, run these requests in the same terminal. Wait for ended and pending=0 before checking the database. An empty outbox means Redis accepted the entries. Consumer processing may still be underway.

```powershell
Invoke-RestMethod "$base/streams/north/start" -Method Post -Headers $streamHeaders
Invoke-RestMethod "$base/streams/north" -Headers $streamHeaders
Invoke-RestMethod "$base/publisher" -Headers $streamHeaders
Invoke-RestMethod "$api/events" -Headers $headers
Invoke-RestMethod "$api/alerts" -Headers $headers
```

Stop the example job with Stop-Job $job. For graceful worker offline events run Uvicorn directly with the same environment and one process, and stop it with Ctrl+C. Force-stopping a process may omit terminal lifecycle events. End the inventory session with PATCH /v1/sessions/{id}/end. Keep the outbox path stable per deployment. Do not share it among running publishers or reuse it against a different Redis environment.

## Wire contract

One stream entry contains exactly one field named body, encoded as JSON. Producers use Pydantic models in src/events.py and consumers use strict Zod schemas in backend/src/projection.ts. Unknown fields and unsupported versions fail validation. Use UUIDs for all identifiers except the anonymous slot. The message ID is independent of the Redis entry ID.

| Type | Required fields beyond v=1, id, at (UTC ISO 8601), orgId, workerId and type |
|---|---|
| worker | state online or offline |
| camera | alias, sessionId, state opening, running, paused, reconnecting, stopped, ended or failed |
| behavior | alias, sessionId, sequence ≥1, trackId ≥0, label from config, confidence 0–1 |
| alert | alias, sessionId, behaviorId, message of 1–500 characters |

One binding per source is required. The database verifies worker ownership, session membership and the registered camera source alias. Each accepted estimate gets a UUID. Each hand_raising estimate generates a separate linked alert in the same SQLite commit. Consecutive estimates are distinct observations. No deduplication by person or assumptions about mental state. Stream statuses describe local lifecycle changes only.

## Delivery and recovery

The publisher retries Redis errors with jitter between half and all of a delay ceiling that doubles from 100 ms to 5 s. A local pending row survives restart until XADD succeeds. A lost reply can duplicate the UUID. The SQLite outbox caps pending rows at 10,000. See [outage handling and retention](RELIABILITY.md). Keep local disk available and monitor authenticated GET /v1/publisher for pending, running and error. Redis uses AOF every second, so a host crash can lose recently acknowledged writes. Delivery guarantees depend on retained Redis data. No distributed transaction spans SQLite, Redis and PostgreSQL.

The backend creates storage, analytics and alerts groups at 0 with MKSTREAM. Each consumer has its own random name. Each pass reclaims stale pending work with XAUTOCLAIM, advances a cursor, then reads new entries with XREADGROUP. The owner is checked in Lua before XACK. Each group validates the envelope and acknowledges valid unrelated types without side effects. Storage projects behavior and status, analytics projects behavior totals, and alerts projects alert records. The first behavior consumer creates the journal and behavior in one Prisma transaction. A conditional counted flag and aggregate increment share one transaction. A repeated UUID with changed content is rejected. Foreign references roll back journal insertion.

| Environment variable | Default | Purpose |
|---|---:|---|
| EVENT_STREAM | poseintel:v1 | Shared source key |
| CLAIM_MS | 30000 | Minimum pending idle time before redelivery |
| MAX_DELIVERIES | 5 | Total deliveries allowed before a failed attempt is quarantined |
| RETENTION_MS | 86400000 | Age target checked every 30 seconds |
| DLQ_LIMIT | 10000 | Maximum entries in the shared dead-letter stream |

Use positive integers. Set CLAIM_MS above the slowest expected batch time. Retry counts come from the Redis pending list. Failed processing leaves the message pending. Recognized database outages bypass quarantine. For other errors the final failure appends sourceId, group, attempts, reason and original body to EVENT_STREAM:dead and acknowledges the source in one Lua operation. Multiple groups may quarantine the same invalid envelope. Retention uses XTRIM MINID with the oldest pending or delivered boundary across groups, preserving unread work and the boundary millisecond. Backlogs can exceed the age target. PostgreSQL records are independent of stream trimming.

To inspect from the project root with the Compose environment loaded, run

```powershell
docker compose exec redis sh -c 'REDISCLI_AUTH=$REDIS_PASSWORD redis-cli XINFO GROUPS poseintel:v1'
docker compose exec redis sh -c 'REDISCLI_AUTH=$REDIS_PASSWORD redis-cli XPENDING poseintel:v1 storage'
docker compose exec redis sh -c 'REDISCLI_AUTH=$REDIS_PASSWORD redis-cli XRANGE poseintel:v1:dead - + COUNT 5'
```

After correcting a dependency or binding, replay a reviewed valid body with its original UUID using XADD on the source stream. Do not change a previously committed payload under its UUID. Invalid content needs correction and review before replay. No automatic dead-letter loop.

## Tests

Run python -B -m pytest -q -p no:cacheprovider in Posture Detection. In backend with REDIS_URL and DATABASE_URL set as above and the Python environment active, run

```powershell
$env:DATABASE_URL = $env:DATABASE_URL.Replace('schema=public','schema=phase2_test')
$env:POSEINTEL_TEST_REDIS = '1'
$env:PYTHON = (Get-Command python).Source
npm.cmd run build
npm.cmd run migrate
npm.cmd test
```

Use a separate terminal for tests. The inherited phase2_test schema is required. Tests use random Redis keys and clean up those keys. Test organizations remain in the test schema. Without POSEINTEL_TEST_REDIS=1 the Redis integration suite is skipped.

## Phase 5 managed producers

Distributed workers automatically receive session bindings. No POSEINTEL_BINDINGS file is needed for worker.py. Managed camera, behavior and alert envelopes add cameraId and fence (positive integer). In pool mode, the Redis publication script checks each assignment atomically and rejects stale metadata before append. The consumer validates the stored session and allocation. Manual sessions use the original schema and cannot claim a managed allocation. See [distributed inference](DISTRIBUTED.md).

## Phase 8 | Correlation

Version 1 envelopes accept an optional W3C traceparent string. With monitoring enabled, the prediction and related alert carry the publication context. Upgrade consumers before enabling producers. See [observability](OBSERVABILITY.md).
