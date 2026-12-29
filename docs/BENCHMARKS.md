# Phase 1 | 18 December 2026

Windows x64, AMD Ryzen 5 5600H, eight PyTorch threads, CPU only. Python 3.14.7, torch 2.14.0+cpu, Ultralytics 8.4.153, NumPy 2.5.2 and OpenCV 5.0.0. The bundled 478 × 850 classroom clip reports 29.9983 FPS. Both runs read all 365 frames with stride 2. Each evaluated 182 frames and accepted 189 person-frame estimates.

| Run | Sampled frames/s | P50 ms | P95 ms | P99 ms |
|---|---:|---:|---:|---:|
| [Original with FPS supplied](benchmarks/baseline.json) | 15.40 | 63.91 | 71.35 | 80.08 |
| [Modular](benchmarks/refactored.json) | 14.92 | 64.84 | 80.90 | 98.21 |

One sequential trial per version. Each sample spans decode completion to the first writer call, including pose inference, classification and annotation. The first five sampled frames are retained in JSON but excluded from summary statistics. Throughput is 1000 divided by mean milliseconds. Model initialization, decoding, hashing, encoding and display are outside the timing interval. The measured rate fell about 3.2%. Repeated trials would be needed to distinguish a regression from runtime variability. These measurements do not establish live throughput, accuracy or multi-camera capacity.

The complete pre-encode output sequences had the same SHA-256 digest and identical per-sample accepted counts. The separate headless MP4 run decoded 364 frames at 29.998 FPS. The first frame precedes the first sample.

## Reproduce in PowerShell from Posture Detection

Use the environment in the root README. For the recorded direct dependency versions add -c constraints-benchmark.txt to the pip install command. The file does not pin transitive dependencies. Use a trusted source checkout because --legacy executes the supplied Python file.

```powershell
git show 'b7881afbd36f00f2144c6a85af07d43bc886d9cd:Posture Detection/src/Inference.py' | Set-Content -Encoding utf8 legacy_local.py
python -B benchmark.py before.local.json --legacy legacy_local.py
python -B benchmark.py after.local.json
python -c "import json; a,b=[json.load(open(p+'.local.json')) for p in ('before','after')]; assert a['counts']==b['counts'] and a['sha256']==b['sha256']"
```

The original run used the upstream modules with OUTPUT_FPS injected from video metadata. Replaying the legacy script in this checkout uses the compatible Train re-export. Use the same runtime for both runs. Cross-platform rendering or numerical differences can change hashes.

## Phase 3 | paced concurrent replay

Same CPU host and bundled 365-frame clip as Phase 1. Python 3.14.7, torch 2.14.0+cpu, OpenCV 5.0.0. Each camera independently decodes the same clip at source cadence. One shared detector/classifier is warmed on one image before timing. Each camera has independent smoothing. No rendering or encoding. One trial per configuration. Wall time includes opening and draining. CPU seconds include all process threads. Aggregate FPS counts completed predictions per wall second across all cameras.

| Cameras | Stride | Queue | Sampled | Processed | Overflow | Expired | Wall s | CPU s | FPS | P50 / P95 / P99 ms |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 4 | 3 | 91 | 91 | 0 | 0 | 12.23 | 90.72 | 7.44 | 70.7 / 83.2 / 87.3 |
| 2 | 4 | 3 | 182 | 113 | 67 | 2 | 12.76 | 95.11 | 8.86 | 437.2 / 561.9 / 603.2 |
| 4 | 4 | 3 | 364 | 112 | 247 | 5 | 12.99 | 101.80 | 8.62 | 436.9 / 551.0 / 720.1 |
| 8 | 4 | 3 | 728 | 113 | 597 | 18 | 12.98 | 112.39 | 8.70 | 447.1 / 538.7 / 609.0 |
| 2 | 8 | 1 | 90 | 90 | 0 | 0 | 12.26 | 95.92 | 7.34 | 137.7 / 251.8 / 294.1 |

Latency spans completed decode to available prediction, including queue wait. The 500 ms age cutoff is checked before prediction, so final latency can exceed it. Stride skips are excluded from drops. Eight concurrent readers completed, but 84.5% of sampled frames were dropped. The lighter two-camera configuration reduced workload and completed every sampled frame in this trial. Reproduce via [the guide](VIDEO.md). [Raw 1–8 traces](benchmarks/streams.json) and [lighter replay](benchmarks/streams-light.json).

## Phase 5 | two-input detector experiment

[Raw trial data](benchmarks/phase5-batch.json). Run python -B benchmark_batch.py local-batch.json in Posture Detection. The existing YOLO detector processed frames 8 and 24 of the sample on Windows, Ryzen 5 5600H CPU, PyTorch 2.14.0+cpu, eight threads. One warm-up for each mode preceded six alternating trials per mode. Docker image preparation was running on the same host. These are detector-only pair times, with no live queueing, feature extraction, classification, event publishing or storage.

| Execution | Median per pair | Detections per input |
|---|---:|---|
| Two sequential calls | 268.43 ms | 2, 2 |
| One batch of two | 225.95 ms | 2, 2 |

The largest absolute difference in corresponding keypoint tensors was 0.000183. Six trials on a single frame pair cannot establish production throughput or the effect on tracking and classification. No batch wait policy was enabled.

## Phase 5 | recovery

The two-replica exercise measured 17.192 s to a stored prediction before predictor warm-up and 8.735 s in the warmed trial. See [raw results](benchmarks/phase5-recovery.json) and [measurement conditions](phases/PHASE_5_REPORT.md). Each mode was exercised once.

## Phase 9 | Local validation

[Measurements and limitations](phases/PHASE_9_REPORT.md) · [Reproduction](phase9/README.md) · [Per-run CSV](phase9/comparison.csv) · [Resource samples](phase9/resources.csv)

Eight inputs completed 62 and 103 of 728 sampled frames in two CPU sweeps. The load-only API burst delivered 400 correct responses at 280.53 ms P95. The observed pause-to-stored-prediction interval was 7.532 s in one trial.

![Sweep comparisons](phase9/repeat.png)
