# Phase 3 report | 18 December 2026

**Local concurrent processing implemented.** File and loopback RTSP checks passed. Webcam adapter behavior passed with a simulated device. Physical camera validation remains open.

## Implementation and files

- Posture Detection/src/sources.py validates operator-configured FILE, WEBCAM and RTSP aliases. src/streams.py manages camera lifecycles, bounded deques, age limits, retries, ordered inference and cleanup.
- service.py adds authenticated FastAPI controls and application shutdown. cameras.example.json configures two independent replays. The original runner, weights, data, NestJS and Prisma remain unchanged.
- tests/test_streams.py and tests/test_rtsp.py cover the new behavior. benchmark_streams.py records throughput and per-camera traces in docs/benchmarks/streams.json and docs/benchmarks/streams-light.json.
- README and docs/VIDEO.md, API.md, ARCHITECTURE.md, DECISIONS.md, BENCHMARKS.md and PROGRESS.md cover operation, design and results.

## Operation and decisions

Use the [operator guide](../VIDEO.md) for startup and demo commands. From Posture Detection run python -B -m pytest -q -p no:cacheprovider and python -B benchmark_streams.py replay.json. The service needs INFERENCE_KEY and POSEINTEL_SOURCES. Start one Uvicorn process.

Independent capture threads keep local I/O concurrent. One model pair limits memory on this CPU host. Per-camera consumers serialize calls to the shared predictor and retain independent votes. Queue overflow favors recent frames. Generation checks invalidate old predictions during pause, stop and reconnect. A small queue and stride 8 were chosen for the demo after measuring the original workload.

## Acceptance evidence

| Gate | Observed result |
|---|---|
| Source adapters | Bundled file decoded through OpenCV FFmpeg. Generated JPEG/RTP over loopback RTSP decoded successfully. Simulated webcam exercised index selection, disconnection, recovery and release. |
| Ordering and bounds | Deterministic tests covered sampling, oldest-frame eviction and age expiry. All 17 replay traces had strictly increasing output sequences and balanced sampled counts. |
| Independent lifecycle | Tests covered pause during inference, file read pause, resume, restart, stop, peer isolation, exhausted retries, backoff interruption, inference failure and shutdown. |
| Controls and regressions | Desktop SQ suite passed 24/24 in 19.55 s with 35 FastAPI/Starlette dependency warnings. Included service authentication, actual model inference and legacy regression tests. |
| Concurrent throughput | All 1/2/4/8 replay runs drained. At eight streams, 113 of 728 samples completed. The lighter two-camera trial completed 90 of 90. See [raw data and measurements](../BENCHMARKS.md). |

No physical webcam, external network feed, long soak or live identity tracking was verified. File copies do not model network jitter. One shared predictor limits throughput. A blocked native device can outlast the shutdown timeout. No backend code changed and the Phase 2 Node suite was not rerun.

Recommended next step is hardware verification using the operator guide. Phase 4 remains unstarted.
