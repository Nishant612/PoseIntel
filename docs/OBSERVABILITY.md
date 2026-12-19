# Phase 8 | Local observability

Use the optional Compose overlay on Docker Desktop for Windows. Prometheus, Grafana and Jaeger are operator tools for the entire local deployment. They aggregate across organizations. Keep them on loopback and never expose them to dashboard users.

## Setup

Use the [local API runbook](API.md) for Node 24, the Python environment and PostgreSQL and Redis credentials. Use the same Compose project name as the existing services. The worker image tag is now poseintel-worker:phase8. From SQ, install the runtime dependencies and build the instrumented worker.

```powershell
Push-Location backend
npm.cmd ci
npm.cmd run build
Pop-Location
Push-Location 'Posture Detection'
python -m pip install -r requirements-observability.txt
docker build -f Dockerfile.worker -t poseintel-worker:phase8 .
Pop-Location
```

For the previously prepared local CPU runtime, replace the docker build command with `docker build -f Dockerfile.worker --build-arg POSE_RUNTIME=poseintel-runtime:phase5 -t poseintel-worker:phase8 .` from Posture Detection. Use a dedicated Python environment to avoid conflicts with unrelated protobuf dependencies.

In the shell where POSTGRES_PASSWORD and REDIS_PASSWORD are configured, set GRAFANA_PASSWORD to a private, unique password. Use a private file outside OneDrive or the checkout. The following commands generate a local credential once, then reuse it.

```powershell
$keyFile = Join-Path $env:LOCALAPPDATA 'poseintel-grafana.key'
if (!(Test-Path $keyFile)) {
  node -e "require('fs').writeFileSync(process.argv[1],require('crypto').randomBytes(32).toString('hex'),{flag:'wx'})" $keyFile
}
$env:GRAFANA_PASSWORD = (Get-Content -Raw $keyFile).Trim()
$env:POSEINTEL_OBSERVE = '1'
$env:OTEL_EXPORTER_OTLP_TRACES_ENDPOINT = 'http://127.0.0.1:4318/v1/traces'
$stack = @('-f','compose.yaml','-f','compose.observability.yaml')
docker compose @stack up -d postgres redis prometheus grafana jaeger
docker compose @stack exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
```

Launch Nest, FastAPI, the event consumer and scheduler using [API](API.md), [events](EVENTS.md) and [distributed inference](DISTRIBUTED.md). Each host process must inherit POSEINTEL_OBSERVE=1. The OTLP endpoint above is the host default. Configure the organization and camera allowlist before starting the pool. Use the overlay for worker startup and later scaling to keep the telemetry settings.

```powershell
docker compose @stack --profile pool up -d --no-build --scale worker=2 worker
```

- [Grafana](http://127.0.0.1:3100) uses admin and the initial password from the file. The initial password only applies when Grafana first initializes its database. Open [Service health](http://127.0.0.1:3100/d/pose-services) and [Video and delivery](http://127.0.0.1:3100/d/pose-pipeline) in the PoseIntel folder. Edit dashboard JSON under observability/dashboards for persistent changes.
- [Prometheus targets](http://127.0.0.1:9090/targets) lists the API, consumer, scheduler and inference listeners on host ports 9464–9467. Worker discovery uses Docker DNS and internal port 9468. The worker port is not published to the host. Host metrics use /metrics on dedicated loopback listeners. Run one process per host role. The optional pool scales inside Compose.
- [Jaeger](http://127.0.0.1:16686) receives OTLP HTTP protobuf on port 4318. Search using the X-Trace-Id response header or a traceId from JSON logs. Grafana Explore can use the provisioned Jaeger data source. A trace ID correlates activity and grants no access rights.

## Reading the dashboards

Prometheus scrapes every five seconds with a three-second timeout. Rates and histogram quantiles need multiple scrapes and use a two-minute window. A new or idle service may show no data. First check the up series. Down means a configured target was unreachable. Unstarted host roles show down. Worker targets disappear after DNS removes them.

| Signal | Interpretation |
| --- | --- |
| HTTP | Histogram labels contain route templates and status codes. The count supplies requests and errors. Percentiles are bucket estimates in seconds. |
| Database | Prisma query events contribute elapsed milliseconds converted to seconds, including transactional statements. SQL text, parameters and result rows are excluded. |
| Video | Frame duration runs from capture timestamp through successful prediction. Prediction time is measured separately. Depth counts queued frames across local streams. Dropped frames distinguish overflow, expiry and generation discard. |
| Delivery | Outbox pending counts local rows. XINFO GROUPS supplies unread lag and delivered pending entries per known group. Unknown lag is omitted. Dead-letter depth is shared across the groups. Projection spans include handler calls that intentionally skip irrelevant message types. |
| Retries | Camera reconnect, outbox retry, heartbeat retry, Redis reclaim, consumer and scheduling retries use separate components. A reclaim can be successful. |
| Workers | Healthy registrations, active assignments, fencing and owner changes have distinct series. Scheduler reassignment duration starts at the last pass that observed the previous owner healthy and ends at grant to a different worker. It excludes the delay to the first stored prediction. The in-memory history resets on restart. |
| Resources | Resident memory is process RSS in bytes. CPU seconds are cumulative process CPU time. Their rate estimates cores consumed. These are process measurements, excluding GPU and whole-host resources. |

To investigate a latency spike, compare HTTP p95 with query p95 and CPU. Check frame drops, then outbox and stream backlog before changing capture rates. Rising unread lag suggests slow or unavailable consumers. Rising pending counts suggest projection or acknowledgement failures. Check retries, PostgreSQL readiness and dead letters. Follow the [reliability procedures](RELIABILITY.md) before replaying events.

## Trace and log boundaries

Nest and FastAPI extract W3C context. Each sampled video prediction starts a frame trace, continues it through publication and places only the fixed-format traceparent field in observed prediction and alert envelopes. Consumers continue that trace on projection. Old envelopes remain valid. Deploy the updated consumer before enabling instrumented publishers. Redis delivery is asynchronous. The camera start HTTP request and subsequent frames have independent traces.

Application logs use JSON with event, service, timestamp and trace and span IDs where a span exists. Audit records retain existing actor and organization identifiers. Avoid sharing raw logs, especially with tenants. Framework and dependency output can still be plain text. Logs remain local on stdout. The stack has no centralized log store. Frames, boxes, camera source URLs, JWTs, SQL and request bodies are excluded from the new telemetry. Keep the OTLP destination trusted. Export is batched and best effort. Every local frame is instrumented while enabled, which adds overhead.

Prometheus retains at most the configured 24-hour or 512 MB time-series budget subject to block cleanup. Jaeger keeps up to 2,000 traces in memory. No long-term telemetry archive is provisioned. Avoid deleting application volumes. To disable monitoring, stop the pool following the distributed runbook, stop prometheus, grafana and jaeger with the overlay, remove POSEINTEL_OBSERVE from host processes and restart them. Recreate workers using only the base Compose file.

## Reproduce the checks

From SQ with the built artifacts and Docker running, leave ports 3100, 4318, 9090, 9464–9467, 16686, 18008, 56573 and 56574 available. Run the following commands separately from normal monitored services.

```powershell
pwsh -NoProfile -File test-phase7.ps1 -SkipPool
pwsh -NoProfile -File test-phase8.ps1
```

The first harness runs Python, Jest and dependency pauses on the Phase 7 test ports. The second creates a fresh sqobs project, disposable credentials, schema phase8_test, a synthetic organization and two real worker replicas using the bundled clip. It checks provisioning and PromQL, injects malformed metadata, pauses the owner, checks trace correlation and verifies metrics. It removes only its own test project and volumes on completion. Keep other services off the reserved ports. See [measured results](phases/PHASE_8_REPORT.md).
