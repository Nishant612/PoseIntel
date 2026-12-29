# SQ Phase 17 | Calibrated CPU candidate

## Release decision

Keep the current service active. The standalone candidate improved accuracy on SCB histories, but the separate video test lost one correct prediction, validation macro F1 declined and three-source CPU throughput remains limited. The candidate has three classes and a separate abstention contract. Production has four classes. No deployed model, service configuration, dashboard, database or prior checkpoint changed.

## Data and model

Selected 107 additional six-frame excerpts (642 RGB frames) from [Classroom Student Behaviors](https://www.kaggle.com/datasets/phamluhuynhmai/classroom-student-behaviors). Only ID1 and ID2 contributed. Phase 16 recording codes were excluded before download. The training job checked previous decoded frame hashes, repeated frames across new excerpts and shoulder visibility. All 107 qualified. No extra validation or test frames entered training. Filename groups cannot establish unique people. Sources and expansion manifests identify the selected frames. Images are not redistributed.

| Training windows | Phase 16 | Phase 17 |
|---|---:|---:|
| Hand raise | 11 | 46 |
| Reading | 77 | 113 |
| Writing | 620 | 656 |
| Total | 708 | 815 |

The frozen Phase 15 features and a new supervised GRU use the original 50% probability blend for available histories. Training used inverse square root weights, label smoothing and seed 17. Minimum video validation negative log likelihood selected epoch 10 out of 15 using 17 clips. Temperature 1.15 minimized SCB validation negative log likelihood over 3,678 examples. These are repeatedly used benchmarks. Recheck on fresh labeled cameras before promotion.

## Paired results

| Sample | Phase 16 accuracy | Phase 17 accuracy | Phase 16 macro F1 | Phase 17 macro F1 |
|---|---:|---:|---:|---:|
| SCB validation | 68.08% | 67.65% | .6385 | .6164 |
| SCB test, 4,125 | 69.72% | 70.50% | .6512 | .6516 |
| SCB test with history, 1,069 | 74.37% | 77.36% | .7070 | .7234 |
| Video test, 21 | 20/21 | 19/21 | .9521 | .9048 |

Temperature scaling preserves argmax. Ten equal-width confidence bins gave validation expected calibration error of 5.32% raw and 2.32% calibrated. Test results were mixed.

| SCB test | Calibration error | Negative log likelihood | Coverage at .70 | Accepted accuracy |
|---|---:|---:|---:|---:|
| Phase 16 | 3.84% | .6913 | 45.19% | 78.76% |
| Phase 17 raw | 2.06% | .6670 | 53.84% | 80.23% |
| Phase 17 calibrated | 2.51% | .6694 | 45.31% | 81.33% |

At .70 the calibrated model accepted 1,869 of 4,125 matched poses. This coverage excludes undetected people. Low-confidence output has a null label. Monitor both abstentions and accepted accuracy.

## CPU replay

Synchronized local files in order of inclusion were Intel, classroom and ClassVision. Each configuration used five warm-up rounds and 40 timed rounds. Each camera has its own ByteTrack history. Shared sequential decode, pose inference and visibility checks were timed once per round. The two classifiers ran in alternating order on the same pooled detections. Each backend estimate adds its own measured time to shared work. Process memory includes both backends. These are short offline measurements with different crowd sizes, not simultaneous live RTSP network or backend load tests.

| Cameras | Average people per round | PyTorch FPS/camera | ONNX FPS/camera | ONNX total FPS | ONNX round p95 | Process peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 4 | 7.00 | 8.30 | 8.30 | 175 ms | 662 |
| 2 | 11 | 4.25 | 4.41 | 8.82 | 249 ms | 797 |
| 3 | 13 | 2.58 | 2.69 | 8.08 | 459 ms | 916 |

At three cameras shared work averaged 306.6 ms and ONNX classification 64.7 ms vs 80.7 ms in PyTorch. Prioritize detector batching or acceleration and test sustained live feeds before adding cameras.

## Artifacts and use

The two FP32 opset 17 graphs cover the behavior model. YOLO, ByteTrack and crop preparation remain outside ONNX. Encoder inputs are float32 Phase 14 pose features [N,28] and uint8 RGB crops [N,128,128,3] using phase15_visual.crop. Output is [N,192]. The head accepts right-padded float32 histories [N,6,192] and int64 lengths [N] from 1 through 6. It outputs calibrated probabilities ordered hand_raising, reading, writing. Use phase17_runtime.Classifier17 with the extracted graph folder, call update(camera, track_ids, pose, rgb) once per processed camera frame including empty frames, and reset(camera) on reconnect. Serialize calls per instance. The wrapper needs NumPy and ONNX Runtime. It leaves production event publishing untouched.

Both graphs passed ONNX checker. Encoder batch sizes 1, 6 and 17 passed. The head had zero class flips over 4,146 test rows and maximum absolute probability difference below 0.000001. Replay differences stayed below 0.000008. A separate wrapper smoke test ran two camera keys and reset isolation. An initial mock returned the wrong ONNX output shape and was corrected. Final Python regression suite passed 65 tests and skipped one Redis lease integration test. Production and Phase 14 to 16 model hashes remained identical.

To reproduce from SQ Posture Detection with the local caches and optional requirements-phase17.txt, use fresh output paths. The original run is in work/run17 and the excerpt cache in work/features17. The expansion extractor reads work/p17/mid000.zip through mid106.zip. The scripts assume existing earlier phase assets.

~~~powershell
$w = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B phase17_train.py $w "$w\repeat17"
python -B phase17_export.py $w "$w\repeat17"
python -B phase17_benchmark.py $w "$w\repeat17" 40
~~~
