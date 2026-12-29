# SQ Phase 18 | CPU pose inference and live stream replay

## Decision

Keep production unchanged. Use 640 for parity checks and try adaptive 512 in staging for throughput. The largest operational gap is the third stream's very low confidence. Investigate camera-specific coverage and test physical cameras over a longer period before rollout. Neither mode delivered 30 independent inferences per second per camera.

## Historical comparison

Posture Detection/README.md claims 88–92% accuracy and 30–40 FPS. The saved models/training_history.json peaks at 77.08% on validation with 236 samples and zero writing examples. Earlier training used a random sample split. docs/BENCHMARKS.md reports 15.40 sampled frames/s from a 29.9983 FPS input with stride two, excluding decoding, encoding and display. No matching independent test result substantiates 88–92%. The original four-class model and the present three-class model do not share a target definition. No accuracy delta between them is justified.

## Matched local replay

Inferences per second per camera, 40 measured rounds after five warm-ups. One round decodes one frame from each file. Legacy uses the bundled four-class checkpoint with tracking disabled and the current compatibility path. Phase 17 uses sequential PyTorch pose plus the existing ONNX behavior models. Phase 18 batches compatible shapes in ONNX, retains separate ByteTrack and behavior histories and pools the behavior inputs. These runs omit rendering and output. No adaptive sampling here.

| Cameras | Legacy | Phase 17 | Phase 18 640 | Phase 18 512 |
|---|---:|---:|---:|---:|
| 1 | 8.80 | 6.09 | 7.67 | 10.10 |
| 2 | 4.37 | 2.93 | 3.42 | 4.40 |
| 3 | 1.49 | 1.76 | 1.83 | 2.80 |

Phase 17's earlier three-camera replay reported 2.69 FPS/camera. This rerun measured 1.76. Single sequential runs are sensitive to machine load. The live test below also uses different resolution, pacing and decoding. Across these overlapping replays at 640 all 1,120 common camera/track outputs agreed on the top label. At 512, 1,040 agreed. Agreement by ID is a diagnostic, not ground truth.

## Labeled behavior evaluation

The same 21 held-out six-frame excerpts from Phase 16 were reprocessed. Per-clip decisions used the last frame with history and the original pose selection rules. PyTorch and ONNX made identical decisions at every matched resolution. This evaluates the clip classifier, not multi-person assignment or sampling.

| Pose size | Correct out of 21 | Missing | Accepted at 0.70 | Correct among accepted |
|---|---:|---:|---:|---:|
| 416, original Phase 17 protocol | 19 | 0 | 17 | 17 |
| 640 | 18 | 1 | 16 | 15 |
| 512 | 20 | 0 | 16 | 16 |

At 512, 20/21 is 95.24% before abstention. The tiny repeated benchmark cannot establish general accuracy. No live accuracy labels were available. Phase 17's larger SCB test result was 70.50% across 4,125 matched observations and 77.36% for 1,069 observations with history. That full benchmark was not rerun with newly extracted poses.

## Live RTSP loopback

Three concurrent localhost RTSP/TCP JPEG streams looped 120 frames per source at 640x360 and 30 FPS. Each mode ran about 30 seconds after warm-up. Readers replace obsolete frames in a one-frame slot. Adaptive scheduling uses the moving average of service time and grayscale thumbnail motion. It can intentionally skip static frames. Camera FPS below is the mean processed rate, including processing of frames with no accepted label. Latency starts at decode completion. It excludes network transit, server startup and dashboard delivery.

| Mode | Received frames | Processed | FPS/camera | p95 ms |
|---|---:|---:|---:|---:|
| Phase 17 | 2,739 | 184 | 2.02 | 794 |
| Phase 18 640 | 2,726 | 260 | 2.86 | 407 |
| Adaptive 640 | 2,709 | 255 | 2.82 | 380 |
| Adaptive 512 | 2,702 | 387 | 4.30 | 244 |

Adaptive 512 processed 14.3% of received frames. At 640, adaptive sampling slightly reduced throughput while improving p95. The 512 speed gain combines resolution, sampling and backend changes. No physical RTSP cameras, WAN faults, sustained soak or production services were exercised.

ClassVision produced zero accepted predictions in every three-stream RTSP trial. A separate single-stream diagnostic processed 65 frames, yielding 130 predictions, median confidence .5505 and one accepted. The first diagnostic incorrectly connected a second client to a one-client fixture and timed out. The corrected standalone server worked. The installed file preview also processed three sources and abstained on all 56 ClassVision observations. Investigate before lowering any threshold.

## Run and rollback

The ZIP includes the three FP32 ONNX graphs, hashes, new scripts and measured outputs. Run from the existing SQ Posture Detection checkout with optional requirements-phase17.txt installed. Pass the extracted graph folder or the existing run18 path. The optional preview respects SQ's local source allowlist, retries and age limits. It uses adaptive sampling and a latest-frame slot in place of configured file stride and queue capacity. It prints aggregate counts only. Stop the preview to return to the existing pipeline.

~~~powershell
$w = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B phase18_preview.py "$w\run18" cameras.example.json --seconds 30 --size 512
~~~

For reproduction use a fresh work root with the same three MP4s, Phase 16 excerpts and labels, and run17 ONNX classifiers. Export to its run18 directory, then run phase18_replay.py with root and 40, phase18_rtsp.py with root and 30, and phase18_accuracy.py with root. The exporter uses opset 17 with dynamic batch and spatial axes. Four random tensor shapes including portrait passed ONNX checks. Maximum raw output error was 0.00152 or less. The offline scripts do not retrain, alter the service or change the four-class event contract.

The SQ test suite passed 69 tests. One Redis-dependent lease test skipped. Original pose, classifier and Phase 17 graph SHA-256 values were unchanged.
