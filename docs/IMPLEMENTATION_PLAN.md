# Acceptance gates

Work in order. Record evidence in docs/phases/PHASE_N_REPORT.md before advancing.

| Phase | Required evidence |
|---|---|
| 1. Audit and modular inference | Audit dependencies and models, preserve legacy API, run critical tests, record reproducible real-clip baseline and compare output. |
| 2. Backend | NestJS and FastAPI OpenAPI contracts, Prisma PostgreSQL migrations for organizations, users, cameras, sessions, workers, events and alerts. Verify pooling, indexes, transactions, JWT, RBAC, tenant isolation, validation, errors, filtering and pagination in Compose. |
| 3. Video | Exercise webcam, file and RTSP adapters with OpenCV and FFmpeg. Verify ordered bounded queues, sampling, stale drops, pause, reconnect, shutdown and concurrent throughput. |
| 4. Events | Validate versioned behavior, camera, worker and alert metadata. Test Redis Streams groups, acknowledgements, reclaim, bounded retry, dead letters, retention and unique IDs under replay. Keep live updates separate. |
| 5. Scheduling | Verify registration, heartbeats, capacity, affinity, fenced lease expiry and automatic reassignment across scaled Compose workers. Evaluate model reuse and batching. Document lost state. |
| 6. Dashboard | Exercise authenticated Next.js, TypeScript, Tailwind and Recharts views for organizations, cameras, previews, events, analytics, workers, alerts, sessions and settings. Test responsive, reconnect, empty and error states. |
| 7. Reliability | Verify timeouts, jitter, circuit breakers, probes, rate limits, secrets, audit, SSRF defenses, anonymous IDs, retention, opt-in storage and resource limits. Inject camera, worker, Redis and database failures. |
| 8. Observability | Provision Grafana and Prometheus. Trace with OpenTelemetry and correlated JSON logs. Verify latency percentiles, traffic, errors, queues, drops, lag, retries, worker recovery, resource and query metrics. |
| 9. Validation | Pytest, Jest, Supertest, Testcontainers, Playwright and k6. Publish raw data, graphs, hardware, fault, soak and 1/2/4/8 stream comparisons where feasible. |
| 10. Delivery | Verify optimized Docker builds, Compose, CI via GitHub Actions, environment templates, API and schema references, demo and EC2/ECS deployment guides. |

Future targets under documented workloads include 4–8 streams, API P95 below 200 ms, recovery within 10 seconds, zero duplicate writes in retry tests, ≥80% critical coverage and 100–500 simulated users. None is established by Phase 1.
