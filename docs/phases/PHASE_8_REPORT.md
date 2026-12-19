# Phase 8 | Observability completion report

**Status** Implemented and verified locally on Windows with Docker Desktop. Phase 9 was not started. Reproduction steps and metric definitions are in the [operator guide](../OBSERVABILITY.md).

## What was verified

The optional Compose overlay ran Prometheus v3.5.0, Grafana 12.3.2 and Jaeger all-in-one 1.76.0 alongside disposable PostgreSQL and Redis instances. The host ran Nest via Supertest, FastAPI via Uvicorn, the scheduler and the consumer. Two instrumented CPU workers processed the bundled file. The final test-phase8.ps1 run exited with status 0 and removed the disposable project and volumes.

| Check | Evidence |
| --- | --- |
| Provisioning | promtool accepted the configuration. Grafana returned both provisioned dashboards, containing 20 panels. All 27 PromQL expressions executed without query errors. Both data source proxies returned live data. |
| Discovery | Six targets were up at the final check. Four host services and two worker containers were discovered. |
| HTTP and logs | The Nest registration response returned X-Trace-Id. HTTP and audit JSON shared the same trace and span IDs. Jaeger returned the API trace. FastAPI continued a supplied W3C trace and exported its publisher endpoint span. |
| Event correlation | A replacement prediction carried its trace context through the worker, Redis envelope and PostgreSQL journal. Jaeger returned frame.predict, frame.publish and project.storage, project.analytics and project.alerts spans for the same trace. The consumer log contained that trace ID. Handler spans can include intentionally skipped event types. |
| Failover | Pausing the owner led to a stored prediction from a different session in 7.478 s, including pause command time. Prometheus recorded one owner change. The scheduler's duration metric ends at the grant. The harness independently timed the first stored prediction. |
| Regression | 35 Python tests and 27 Jest tests passed. Backend build and TypeScript compilation succeeded. The regression harness used a separate test schema and exercised database and Redis pauses. |

## Final live observations

These values came from a short synthetic local run. The API was polled roughly every 1.1 seconds while the pool ran. The table uses results from separate instant queries. Histogram estimates use a two-minute PromQL rate window. First samples and process restarts can affect the estimates.

| Measurement | Result |
| --- | ---: |
| Nest HTTP p50 / p95 / p99 | 11.66 / 24.86 / 44.49 ms |
| HTTP observations across API and inference | 47 |
| Deliberate HTTP 401 responses | 3 |
| Prisma query observations | 1,311 |
| Completed frame observations | 43 |
| Dropped frames | 7 |
| Queued frames at check | 0 |
| Redis unread / pending at check | 0 / 0 |
| Retry counters summed across components | 12 |
| Dead-letter entries after one malformed message reached three groups | 3 |
| Aggregate resident memory | 1,249,460,224 bytes |
| Aggregate cumulative process CPU time | 116.6375 s |

These results show telemetry paths working under a local workload. They do not establish throughput, a sustained latency target, multi-host recovery or production capacity. Dashboard checks used Grafana's HTTP API and Prometheus queries. Browser rendering and visual layout were not inspected. No physical camera or GPU was tested.

## Failures and corrections

- The initial unpinned Node OpenTelemetry installation encountered incompatible peer dependencies. A compatible pinned set and lockfile were installed without forcing peer resolution. npm reported deprecations for some instrumentation packages. The Python test dependencies were installed into temporary isolated target directories. pip warned of protobuf conflicts with unrelated globally installed Google and gRPC packages. Use a dedicated environment. The worker used the existing local phase5 CPU runtime with the new instrumentation layer.
- An initial Jest assertion relied on a particular spelling of a nonnumeric value. Unknown Redis lag now removes the sample instead of reporting a misleading number. The regression test verifies omission.
- On the first live run, Python produced trace flags ending in 03. Overly narrow envelope validation blocked publishing. Both validators now allow the fixed two-hex-digit flag field. Tests cover the actual SDK carrier and Node parsing. The next run correlated the spans and measured 6.984 s to a replacement prediction.
- The two earlier test processes required manual termination after testing. The metrics listener and tracing provider now close explicitly during application shutdown. The final instrumented run exited and cleaned up automatically.

## Remaining operational limits

Metrics are operator-wide. Logs stay local, and Jaeger uses bounded memory. Service failures and temporary unavailability can leave gaps. Each observed prediction adds trace and log overhead. Per-process counters reset on restart. Redis lag and worker health are sampled. No subsequent phase, centralized log storage, persistent tracing archive or production deployment was added.
