# Phase 7 | Local reliability and security

## Operating boundary

Bind Nest, FastAPI and the dashboard to loopback. Keep database, Redis, the operator shell and Docker access private. A Redis operator can write to the shared stream. The consumer validates references, assignments and fences but cannot authenticate a forged event from someone with direct Redis access. Use separate deployments for mutually untrusted operators.

Nest resolves the current user and role from the database on every protected call. Tenant IDs come from that lookup. Composite database keys enforce same-organization links. Inventory updates use scoped identifiers. The manual session end route excludes managed allocations. Each manual publisher accepts one organization. Keep one private source mapping, bindings file, service key and outbox per deployment. Never reuse a spool for another tenant. Workers reject foreign slots on renewal and foreign envelopes before publishing.

Use the [API setup](API.md) and [pool instructions](DISTRIBUTED.md). Store credentials in access-controlled files outside the checkout and OneDrive. Nest accepts JWT_SECRET_FILE and DATABASE_URL_FILE. The Node scheduler and consumer accept REDIS_URL_FILE. Prisma CLI still requires DATABASE_URL. Python accepts INFERENCE_KEY_FILE and uses REDIS_URL for delivery. A specified file takes precedence. Use independent random secrets of at least 32 characters for JWT and inference. Rotate the signing key by restarting Nest, which invalidates existing sessions. The inference key file is read on each check. Compose credentials are still visible to privileged Docker users. Avoid publishing resolved Compose configuration.

## Probes and overload

| Check | Meaning |
| --- | --- |
| Nest GET /health/live | HTTP process responds even during database failure |
| Nest GET /health/ready | Successful PostgreSQL SELECT 1, otherwise 503 |
| FastAPI GET /health | Process responds |
| FastAPI GET /ready | Service key is configured, otherwise 503. Model loading remains lazy |
| FastAPI GET /v1/publisher | Authenticated backlog, thread and error status |
| npm.cmd run pool | Worker heartbeat and assignment state, using the existing scheduler environment |

Nest admits up to 600 API requests per process per fixed minute, including at most 20 login or registration attempts. Excess calls return 429 and Retry-After. These shared loopback limits can affect other tenants. Node caps connections at 128, header reception at 10 s and request reception at 15 s. FastAPI admits four concurrent API requests and 240 per fixed minute. Uploads have a 10 s deadline, 5 MiB limit and 8 MP decoded limit. These budgets do not interrupt a native prediction or a stalled webcam driver.

Nest writes audit events for mutations and HTTP errors to stdout with time, method, route template when available, status and resolved user and organization IDs. FastAPI uses the Uvicorn logger for admitted API calls. Restrict access to logs. Do not log bodies, query strings, secrets or frames. Operator-managed log rotation is required. Audit output has no tamper-resistant storage.

PostgreSQL connections have 3 s connect, 5 s socket and pool timeouts with five connections per client. Node Redis clients use 2 s connection and 3 s command timeouts. Reconnect delays use jitter up to 5 s. Database readiness, identity lookup, consumer projection and scheduling use independent breakers. Three consecutive qualifying failures open a breaker for five seconds. One caller tests recovery. Identity lookup and projection count dependency errors only. A database outage leaves the entry pending instead of explicitly quarantining it. Redis still increments delivery counts on reclaim. A later non-transient failure can exhaust the remaining budget. No automatic HTTP write replay occurs.

During an outage, check liveness, readiness, publisher backlog, Redis health and spare worker capacity. Restore the dependency and wait for the next probe or reclaim. Check the dead-letter stream before manual replay. Keep stable message IDs. Do not flush Redis or delete pending rows to recover. SQLite refuses the whole incoming batch above 10,000 pending rows. Affected streams can fail and must be restarted once capacity returns.

## Source and storage policy

Only trusted configuration can name a source. API clients supply aliases. RTSP is disabled until POSEINTEL_RTSP_HOSTS lists exact numeric IPs separated by commas without spaces. Use rtsp://192.0.2.10:554/live as a syntax example only. Hostnames, credentials, queries, fragments, link-local addresses and non-RTSP URLs fail validation. Only approve trusted camera endpoints. Native media libraries can follow redirects or embedded references. Restrict outbound network destinations at the host or network boundary as well. Use trusted local MP4, AVI, MOV, MKV or WebM files. Keep private configuration outside the checkout.

The service performs no frame recording. The legacy offline video entry point still writes its explicitly requested output. Local metadata publication requires POSEINTEL_BINDINGS and a configured outbox. Distributed publication requires the pool profile, trusted sources and scheduler camera allowlist. API writes are explicit. Event reads retain trackId for compatibility and add anonymousSlot derived from organization, session and detection slot. This token is reproducible and session-scoped. It cannot establish a person's identity, continuity or mental state.

Compose caps CPU, memory and process counts. The worker runs with a read-only root filesystem, dropped capabilities and 256 MiB of temporary space. Its temporary outbox can be lost when the container stops. The native SQLite outbox can persist on local disk. Redis has a 256 MiB no-eviction budget inside a 512 MiB container. At capacity writes can fail. Monitor disk and memory separately.

## Retention

Use [Redis retention and dead-letter controls](EVENTS.md). PostgreSQL cleanup is an explicit operator action. From backend with the correct database selected, set POSEINTEL_ORG_ID to one organization UUID and RETENTION_DAYS to an integer from 1 to 3650. Run the preview first.

```powershell
node dist/retention.js
```

Review the tenant and counts. To remove the eligible data, run `node dist/retention.js --apply`. The cutoff is recomputed each run. One serializable transaction deletes expired alerts, alerts referencing expired observations and expired observations. Journal payloads older than the cutoff become UUID tombstones so a replay cannot recreate those records. Journal identifiers, tenant, type, timestamps, count flags, aggregate counts, sessions, inventory and accounts remain. Late arrivals without a tombstone can require another pass. This command does not clean backups, SQLite, logs or Redis. No cleanup is scheduled. Investigate any timeout before retrying.

## Reproduce the failure suite

Use Node 24, PowerShell 7, Docker Desktop Linux containers and the Python environment from [API setup](API.md). From SQ, build the backend and worker first. Production database credentials are unnecessary for the disposable suite.

```powershell
Push-Location backend
npm.cmd ci
npm.cmd run build
Pop-Location
Push-Location 'Posture Detection'
docker build -f Dockerfile.worker -t poseintel-worker:phase8 .
Pop-Location
pwsh -NoProfile -File ./test-phase7.ps1
```

Use a child shell as shown. The harness generates credentials, creates a fresh project with the existing pool test prefix and uses loopback ports 56473 and 56474, database schema phase2_test and a new Redis volume. It pauses only test containers. Its finally block removes that project's containers and volumes. Use -SkipPool for regression and dependency faults without the worker image, -OutagesOnly for dependency pauses, or -PoolOnly for the two-replica exercise. If interrupted, inspect the printed project name before cleanup. Never use a production Compose project for fault injection.
