# Phase 2 | local REST services

Run from the project root in PowerShell. Install Node 24, Docker Desktop with Linux containers and Python with a compatible PyTorch build. Compose supplies PostgreSQL and Redis. See [Phase 4](EVENTS.md) to enable event delivery. Run the APIs on the host. This keeps the existing local model paths intact.

## PostgreSQL and NestJS

Set DATABASE_URL to the full PostgreSQL connection string in the backend process environment. For a hosted connection, [see the private file option](DISTRIBUTED.md). The following local setup assigns a local URL instead. POSTGRES_PASSWORD is only a password for the local PostgreSQL container.

Keep the database password outside synced folders. The following commands create a random password once under LocalAppData and reuse it for the local volume. Choose a different password file for a different installation. Keep the same Compose project name across restarts.

```powershell
$keyFile = Join-Path $env:LOCALAPPDATA 'poseintel-local-db.key'
if (!(Test-Path $keyFile)) {
  node -e "require('fs').writeFileSync(process.argv[1], require('crypto').randomBytes(24).toString('hex'),{flag:'wx'})" $keyFile
}
$env:POSTGRES_PASSWORD = (Get-Content -Raw $keyFile).Trim()
$env:PG_PORT = '55432'
$redisFile = Join-Path $env:LOCALAPPDATA 'poseintel-local-redis.key'
if (!(Test-Path $redisFile)) {
  node -e "require('fs').writeFileSync(process.argv[1], require('crypto').randomBytes(24).toString('hex'),{flag:'wx'})" $redisFile
}
$env:REDIS_PASSWORD = (Get-Content -Raw $redisFile).Trim()
$env:REDIS_PORT = '56379'
$env:REDIS_URL = "redis://:$($env:REDIS_PASSWORD)@127.0.0.1:$($env:REDIS_PORT)/0"
docker compose up -d --wait
$env:DATABASE_URL = "postgresql://pose:$($env:POSTGRES_PASSWORD)@127.0.0.1:$($env:PG_PORT)/pose?schema=public"
$env:JWT_SECRET = node -p "require('crypto').randomBytes(32).toString('hex')"
Set-Location backend
npm.cmd ci
npm.cmd run build
npm.cmd run migrate
npm.cmd start
```

Open [Swagger UI](http://127.0.0.1:3000/docs) or [OpenAPI JSON](http://127.0.0.1:3000/docs-json). Restarting with a new JWT secret invalidates existing tokens. Stop the host process with Ctrl+C and use docker compose stop from the root to release the port. Compose reads POSTGRES_PASSWORD, PG_PORT, REDIS_PASSWORD and REDIS_PORT from the environment. The blank template is .env.phase4.example. Keep real secrets out of version control and synced folders.

## Try the API

Use a second PowerShell terminal. Registration requires a globally unique email and a 12–128 character password. Each registration creates a new organization. Use POST /users to add a viewer to the same organization.

```powershell
$api = 'http://127.0.0.1:3000/v1'
$login = @{email="demo-$([guid]::NewGuid())@example.org"; password=(node -p "require('crypto').randomBytes(16).toString('hex')")}
$body = ($login + @{organization='Local lab'}) | ConvertTo-Json
$auth = Invoke-RestMethod "$api/auth/register" -Method Post -ContentType application/json -Body $body
$headers = @{Authorization="Bearer $($auth.accessToken)"}
$cam = @{name='North'; kind='RTSP'; source='north-1'} | ConvertTo-Json
Invoke-RestMethod "$api/cameras" -Method Post -Headers $headers -ContentType application/json -Body $cam
Invoke-RestMethod "$api/cameras?kind=RTSP&q=north&page=1&limit=20" -Headers $headers
```

All paths below use /v1. Tokens expire in one hour. Both ADMIN and VIEWER can read their own organization's operational records. User lists and all authenticated writes require ADMIN. Clients cannot choose orgId or role. Lists are arrays sorted by createdAt and id descending. Page defaults to 1 and limit to 20. Maximums are 10,000 and 100 respectively.

| Path | Methods | Input or behavior |
|---|---|---|
| /auth/register, /auth/login | POST | Public. Email and password, plus organization at registration. Returns accessToken, tokenType and expiresIn. |
| /organization | GET, PATCH | Rename using name. |
| /users | GET, POST | Email and password for a viewer. Password hashes are excluded. |
| /cameras | GET, POST | Optional kind and case-insensitive name search q. Create using name, kind (FILE, WEBCAM, RTSP) and source alias. |
| /cameras/{id} | GET, PUT, DELETE | Replace all editable fields or delete an unreferenced camera. |
| /workers | GET, POST | Name and integer capacity 1–1024. Inventory only. |
| /sessions | GET, POST | cameraId and workerId from the same tenant. |
| /sessions/{id}/end | PATCH | Set endedAt on an open session. |
| /events | GET, POST | sessionId, nonnegative trackId, lowercase label and numeric confidence 0–1. |
| /alerts | GET, POST | eventId and message (1–500 characters). |

Camera source is an opaque local alias up to 80 characters. No network connection is attempted. Workers, sessions, events and alerts are manually recorded metadata. A session can receive historical estimates after it ends. Labels are observations only.

Successful creates return 201. Login, reads, updates and deletion return 200. Errors use {"statusCode":400,"message":"..."}. Expect 400 for validation, 401 for authentication, 403 for insufficient role, 404 for missing or foreign tenant camera IDs and 409 for unique or relationship conflicts.

## FastAPI

In a separate terminal from the root, activate a Python virtual environment and run

```powershell
Set-Location 'Posture Detection'
python -m pip install -r requirements-dev.txt
python -B -m pytest -q
$env:INFERENCE_KEY = node -p "require('crypto').randomBytes(32).toString('hex')"
python -B -m uvicorn service:app --host 127.0.0.1 --port 8000
```

[Swagger UI](http://127.0.0.1:8000/docs) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) describe GET /health and POST /v1/predict. Send raw image/jpeg with X-Inference-Key matching the service environment variable (minimum 32 characters). The key is separate from user JWTs. The response is an array of slot, box [x1,y1,x2,y2], label and confidence. Empty arrays indicate no accepted predictions. No image is persisted. The model loads on first use and resets slot votes for each image. Invalid JPEG, excessive size, incorrect type and unavailable model return 400, 413, 415 and 503 respectively. Limits are 5 MiB and 8 million pixels. Health reports process availability only.

## Integration tests

From backend with the database environment set as above and the server stopped, use a dedicated schema. Tests create uniquely named fixture organizations and retain them in that schema. They refuse to run on public.

```powershell
$original = $env:DATABASE_URL
try {
  $env:DATABASE_URL = $original.Replace('schema=public','schema=phase2_test')
  npm.cmd run build
  npm.cmd run migrate
  npm.cmd test
} finally {
  $env:DATABASE_URL = $original
}
```

## Phase 3 local controls

See [concurrent video](VIDEO.md) for the separate trusted-operator endpoints GET /v1/streams/{alias} and POST /v1/streams/{alias}/{action}. Only explicitly configured aliases are available. Starting the service alone does not activate a camera.

## Phase 5 | pool mode

See [distributed inference](DISTRIBUTED.md) for the scheduler and CLI status commands. Do not use the manual session end endpoint or edit source aliases for active distributed assignments. The pool owns those session lifecycles. Keep the service-key local control API and worker process separate.

## Phase 7 | Local controls

See [reliability](RELIABILITY.md) for probes, rate limits, audit output, credential files and retention. Events include anonymousSlot alongside trackId. A session with a managed allocation cannot be ended manually. Overload can return 429 and unavailable dependencies can return 503.
