# PoseIntel | Phase 9 validation

19 December 2026 · Desktop SQ · Local measurements

**Acceptance remains open.** All 66 automated tests passed in the final runs. The worker recovered within ten seconds in one pause trial. All 1,200 authenticated reads returned the expected camera, but every burst exceeded the 200 ms P95 target. Eight active inputs overwhelmed the shared CPU model.

## Video capacity

Windows, AMD Ryzen 5 5600H, 12 logical processors, 7.34 GiB visible RAM. Python 3.14.7, PyTorch 2.14.0 CPU with eight threads, OpenCV 5.0.0. CUDA unavailable. Each camera independently decoded the same paced 365-frame classroom clip. One warmed model served independent tracking histories. The queue held three frames and rejected frames older than 500 ms before inference. Inference can finish after that deadline.

|Streams|Sampled|Completed A / B|FPS A / B|Drop % A / B|P95 ms A / B|
|---:|---:|---:|---:|---:|---:|
|1|91|36 / 91|2.79 / 7.44|60.44 / 0.00|1053 / 396|
|2|182|69 / 90|5.33 / 6.97|62.09 / 50.55|703 / 634|
|4|364|49 / 119|3.77 / 9.25|86.54 / 67.31|951 / 553|
|8|728|62 / 103|4.74 / 7.95|91.48 / 85.85|695 / 581|

![Two replay sweeps](../phase9/repeat.png)

FPS includes opening and drain across all cameras. Drops exclude deliberate stride-4 skips. P95 measures local frame timestamp through prediction for completed frames. At eight cameras even the better run processed only 12–14 frames per camera. Dropping stale work limits latency, so low latency alone gives a misleading picture. Test lower sampling demand before admitting more cameras per CPU worker.

![First replay throughput, drops and latency](../phase9/streams.png)

Sweep A overlapped dashboard builds and integration work. Sweep B began during the repeat backend suite. The host also ran unrelated containers. These are two observations under variable load. They cannot establish a speedup or sustainable capacity.

## Memory and processing

The first sweep and 12 additional single-stream replays completed 1,142 predictions in 16 runs. Across 224.14 seconds of sampling, peak observed process RSS was 634.86 MiB. The final four clips each completed 91 of 91 samples. CPU use reached an average of 576.9% for eight streams in sweep A, where 100% means one logical processor. Working set can fluctuate under Windows memory pressure. This short run cannot establish long-term memory stability.

![Replay process memory and CPU](../phase9/resources.png)

## Authenticated API load

Node 24.19, NestJS, Prisma, PostgreSQL 16 and Redis 7.4 on Docker Desktop. Each k6 1.2.3 burst used 100 virtual users with four sequential GET /v1/cameras requests each, one shared JWT and one expected camera. No think time. Each trial started a fresh API and database. Connection establishment is outside k6 HTTP request duration.

|Trial|Correct|Requests/s|Median ms|P95 ms|P99 ms|
|---|---:|---:|---:|---:|---:|
|During first replay|400/400|224.46|392.04|550.37|566.59|
|During repeat|400/400|274.80|344.90|456.39|474.96|
|Load only|400/400|406.08|221.63|280.53|356.34|

The load-only P95 missed by 80.53 ms. These short bursts exercise the lower end of the user target. They do not establish sustained throughput, 500-user capacity or concurrent login performance. Profile tenant lookup and database wait time before tuning.

## Reliability and correctness

- Pytest passed 35 tests in 20.26 s with 42 warnings. Coverage includes camera reconnect, exhausted retries, stale frames, pause, shutdown and peer isolation.
- Jest passed 29 tests across six suites in 40.118 s with Supertest and actual Testcontainers databases. Lost acknowledgement and duplicate delivery produced one behavior row, one alert and one aggregate increment. The Python publisher test checked journal count against emitted messages, empty pending lists and zero dead letters.
- Jest measured 660/804 backend lines (82.08%), 80.30% statements and 70.81% branches in exercised compiled modules. Consumer line coverage was 54.54% and scheduler coverage was 74.24%. The overall line result does not establish 80% coverage for every critical module or Python.
- The Next.js build passed. Playwright passed two fixture-based Chrome tests at widths 390 and 1366 in 26.3 s. Live browser-to-worker behavior remains unverified.
- Docker pause triggered PostgreSQL failure detection in 5,070 ms and Redis failure detection in 3,008 ms. Both recovered. A pending projection committed once after reclaim. Detection durations exclude recovery.
- Pausing the owning worker took 203 ms. Takeover occurred at 6,382 ms and a replacement prediction reached storage at 7,532 ms from pause initiation. Fence advanced from 6 to 7 with zero stale owner events after takeover. Tracking history resets. A pause exercises lost heartbeats. Abrupt process termination and repeated recovery percentiles remain untested.

## Changes and reproduction

Added backend/test/phase9.js for isolated migrations, tests and load, backend/test/load.k6.js for authenticated assertions and backend/test/phase9.test.js for aborted HTTP requests and trace failure propagation. Updated backend/package.json and package-lock.json with Testcontainers. Added Posture Detection/benchmark_phase9.py around the original replay, docs/phase9 for data, graphs and instructions, this report, and updates to .gitignore, BENCHMARKS.md and PROGRESS.md. No changes to models, inference or production rate limits.

From SQ after dependency setup, run the following in PowerShell. See the [reproduction guide](../phase9/README.md) for prerequisites and data handling.

~~~powershell
Push-Location backend
node test/phase9.js
Pop-Location
./test-phase7.ps1 -OutagesOnly
./test-phase7.ps1 -PoolOnly
Push-Location dashboard
npm.cmd run build
npm.cmd test
Pop-Location
Push-Location 'Posture Detection'
python -B benchmark_phase9.py
python -B benchmark_streams.py ../docs/phase9/second.json
Pop-Location
Push-Location docs/phase9
python -B graphs.py
Pop-Location
~~~

The initial Phase 7 wrapper failed Python collection and one Jest fixture because Redis was missing from Python. The first dashboard build lacked Next.js. Installed test dependencies locally, restored dashboard dependencies and reran affected tests successfully. Fault evidence comes from the original wrapper. The backend used the existing dist build. SQ lacked Git metadata, so no revision or clean-tree claim is available.

**Next step** — stay in Phase 9 for a sustained soak, repeated crash trials, improved consumer and scheduler coverage and capture-to-persistence timing. The local frame and failover timings do not measure steady-state end-to-end delivery. Phase 10 remains untouched.
