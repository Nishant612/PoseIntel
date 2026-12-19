# Phase 9 reproduction on Windows

Use a disposable copy of SQ with the original model and classroom clip, Docker Desktop Linux containers, Node 24, Python 3.14 with the Phase 1 inference environment, Chrome and PowerShell 7. Keep the Phase 8 worker image available as poseintel-worker:phase8. See docs/DISTRIBUTED.md for worker setup. These commands overwrite benchmark output. Archive the previous evidence first. Use local Docker only. The tests create temporary databases and credentials and exercise the real API on loopback.

~~~powershell
python -m pip install -r 'Posture Detection/requirements-dev.txt' matplotlib
Push-Location backend
npm.cmd ci
npm.cmd run build
node test/phase9.js
Pop-Location
./test-phase7.ps1 -OutagesOnly
./test-phase7.ps1 -PoolOnly
Push-Location dashboard
npm.cmd ci
npm.cmd run build
npm.cmd test
Pop-Location
Push-Location 'Posture Detection'
python -B benchmark_phase9.py
Pop-Location
Push-Location docs/phase9
python -B graphs.py
Pop-Location
~~~

Stop on nonzero exit. The Testcontainers harness starts fresh PostgreSQL and Redis, migrates, runs Pytest and Jest, then seeds one tenant and camera. Use node test/phase9.js --load-only for a fresh load trial. Docker Desktop must route host.docker.internal to the host. k6 reports a failure for incorrect responses, transport errors or fewer than 400 requests. Compare p95 with 200 ms separately. The burst stays below the 600 requests per minute limit. A shared token isolates authenticated reads. This does not exercise concurrent logins or many tenants.

The replay wrapper samples process working set and CPU every second. The first CPU reading initializes the counter. It reuses the Phase 3 benchmark and one warmed model. After the sweep it recreates a single stream for each additional clip in the same process. Use --soak 300 for roughly an hour at the original clip cadence. The wrapper retains per-frame measurements, so account for growing result arrays in long trials. Run separately on an idle host for capacity planning. Use comparison.csv for the sweep and all subsequent clips in execution order. Graph generation checks ordering, queue bounds and frame conservation. Keep the default replay settings for comparisons.

For the second sweep, run python -B benchmark_streams.py ../docs/phase9/second.json from Posture Detection before regenerating graphs. Save k6.json as k6-overlap.json after trial one and k6-second.json after trial two, then use --load-only for the last k6.json. The first two trials overlapped video replay. Run order and host load affect results. The browser, fault and test text files are filtered console excerpts. Coverage paths in the archive are relative to backend.
