# Progress

- Phase 1 accepted. [Original inference parity](phases/PHASE_1_REPORT.md).
- Phase 2 accepted. [Backend report](phases/PHASE_2_REPORT.md) and [setup](API.md).
- Phase 3 verified locally. [Video report](phases/PHASE_3_REPORT.md). Physical camera verification remains open.
- Phase 4 accepted locally. [Event report](phases/PHASE_4_REPORT.md) and [runbook](EVENTS.md).
- Phase 5 verified locally. [Report](phases/PHASE_5_REPORT.md) and [distributed inference guide](DISTRIBUTED.md). Two Compose replicas demonstrated lease expiry, reassignment and stale output rejection. Recovery to a stored prediction took 17.192 s before warm-up and 8.735 s in one warmed trial. 30 Python tests and 19 Jest tests passed.

- Phase 6 implemented and fixture-tested. [Dashboard](../dashboard/README.md) and [report](phases/PHASE_6_REPORT.md). Live integration remains open.

- Phase 7 implemented and verified locally. [Report](phases/PHASE_7_REPORT.md) and [operations](RELIABILITY.md). 34 Python and 25 Jest tests passed. PostgreSQL and Redis pause checks recovered. Two-worker failover produced a stored prediction after 7.291 s in one trial.

- Phase 8 implemented and verified locally. [Report](phases/PHASE_8_REPORT.md) and [operator guide](OBSERVABILITY.md). Six Prometheus targets, two Grafana dashboards, 20 panels and 27 PromQL expressions verified. OpenTelemetry linked real worker predictions to consumer logs and spans. 35 Python and 27 Jest tests passed. Stop before Phase 9.

Open limits include CPU saturation, tracking history loss after reassignment, single Redis availability, cold initialization, dependency warnings and the absence of multi-host testing. See [acceptance gates](IMPLEMENTATION_PLAN.md).

- Phase 9 in progress. [Validation report](phases/PHASE_9_REPORT.md). 35 Python, 29 Jest and two Playwright tests passed. 1,200 correct k6 responses. P95 exceeded target. Worker pause recovery took 7.532 s. Sustained memory, crash trials, critical coverage and end-to-end delivery timing remain open.

- Phase 10 implemented locally by explicit request. [Delivery report](phases/PHASE_10_REPORT.md) and [runbook](DEPLOYMENT.md). All five images built. 35 Python, 29 Jest and two Chrome fixture tests passed. Live Chrome verified authentication, camera inventory and events against the deployed stack. Hosted Actions execution and a staging release remain unverified. Phase 9 gaps remain open.

- Phase 11 offline pilot implemented. [Dataset and evaluation report](phases/PHASE_11_REPORT.md). 1,084 matched observations, 40 tests passed, one Redis test skipped. Classroom independence and match quality remain unverified.

- Phase 12 implemented locally. [ByteTrack and coverage report](phases/PHASE_12_REPORT.md). 44 passed, one Redis skip. SCB match coverage increased to 54.0%. Annotated tracking and deployment tests remain open.

- Phase 13 implemented locally. [Visibility and filtering report](phases/PHASE_13_REPORT.md). 48 tests passed, one Redis skip. 900 paired frames. Label changes unchanged, prediction coverage down one percentage point. Accuracy and delay remain unverified.

- Phase 14 offline comparison completed. [SCB training report](phases/PHASE_14_REPORT.md). 6,864 images, 27,897 retained poses. Test macro F1 0.622 MLP and 0.596 XGBoost. 53 tests passed and one Redis skip. Runtime unchanged. Classroom independence remains unverified.

- Phase 15 offline hybrid trained. [Training and evaluation](phases/PHASE_15_REPORT.md). Hybrid macro F1 0.643 SCB and 0.572 external. 58 tests passed, one Redis skip. Production unchanged. GRU gains small.

- Phase 16 supervised GRU trained offline. [Phase 15 comparison and control](phases/PHASE_16_REPORT.md). SCB history macro F1 .7070. New test 20/21. 62 passed and one Redis skip. Production unchanged.

- Phase 17 offline candidate tested. [Readiness report](phases/PHASE_17_REPORT.md). 815 training windows, 4,146 ONNX parity checks, 2.69 FPS/camera with three local streams. 65 tests passed and one Redis skip. No deployment.

- Phase 18 opt-in ONNX pipeline implemented. [Replay, live RTSP and accuracy report](phases/PHASE_18_REPORT.md). Three loopback streams reached 4.30 FPS/camera at adaptive 512. Low third-camera confidence remains unresolved. 69 tests passed and one Redis skip. Production unchanged.

- Phase 19 DirectML preview and optional recovery head verified. [Report](phases/PHASE_19_REPORT.md). Single-stream loopback processed 1,801/1,801 frames over 60 seconds. SCB accuracy 72.44%. 73 tests passed and one Redis skip. Production unchanged.
- Phase 20 experimental six-class mobile preview. [Report](phases/PHASE_20_REPORT.md). SCB 75.05%, expanded clips 60.20%, lower SCB macro F1. Desktop DirectML 35.27 FPS on classroom replay. Physical phone unverified. 79 passed, one Redis skip. Production unchanged.

- Phase 21 integrated opt-in INT8 inference. [Report](phases/PHASE_21_REPORT.md). 76.53% on six-class clips, 70.74% SCB. Lower accepted counts. Android hardware untested. 81 passed, one Redis skip.

- Phase 22 [website posture preview](phases/PHASE_22_REPORT.md). Auto 86/98 clips, 8.03 desktop browser FPS on separate replay. SCB 68.58%. 81 tests passed, one Redis skip.

- Phase 23 backend Git ignore rules added. [Report](phases/PHASE_23_REPORT.md). Ignore patterns verified locally; Python test collection remains blocked by missing `redis` and `onnxruntime` packages.
