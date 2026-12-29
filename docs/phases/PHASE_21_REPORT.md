## Phase 21 — optional six-class classroom model

SQ now supports a second classifier in the existing Python Engine.load, analyze.py and live_preview.py paths. The original posture_classifier.pth, YOLO weights, Phase 20 checkpoint, API and dashboard defaults remain unchanged. The six observable labels have their own ID mapping. Never interpret a posture as a mental state. Do not feed these IDs into the legacy four-label API.

### Run locally

From Posture Detection, use the SQ Python environment with ONNX Runtime installed (tested with CPU onnxruntime 1.32.0). The classifier lives at models/phase21/behavior21.onnx. The commands below select the experimental model for a local recording or camera. Omit --phase21 to use the original model. In Python call Engine.load(Settings(image_size=320), phase21=True) and predict(frame) with BGR pixels. Create a separate engine per stream and reset on reconnect.

~~~powershell
python analyze.py "classroom.mp4" --playback --phase21
python live_preview.py --camera 0 --phase21
~~~

The model reuses the normal YOLO pose detector, session tracking and occlusion assessment. It batches 28 pose features and 32×32 RGB crops, blends 40% current probabilities with 60% previous per-track probabilities, and applies the configured confidence gate (default 0.70). Predictions with insufficient pose evidence are skipped. The recording path retains its existing stride. Six-way scores are uncalibrated. Keep this option experimental while coverage and reading accuracy remain low.

### Comparison with Phase 20

| Measure | Phase 20 | Phase 21 FP32 | Phase 21 raw INT8 | Phase 21 selected INT8 |
|---|---:|---:|---:|---:|
| Six-class clip accuracy, 98 clips | 60.20% | 59.18% | 55.10% | 76.53% |
| Clip macro F1 | 0.6504 | 0.6345 | 0.5360 | 0.7063 |
| Facing forward, 32 clips | 5 | 3 | 4 | 24 |
| Legacy 21 clips correct | 19 | 18 | 16 | 16 |
| SCB matched-person accuracy, 4,125 rows | 75.05% | 70.86% | 70.88% | 70.74% |
| SCB macro F1 | 0.6225 | 0.6433 | 0.6430 | 0.6323 |
| Classifier bytes | 101,585 | 101,252 | 41,503 | 42,489 |
| CPU median classifier ms, batch 1 | 0.169 | 0.145 | 0.221 | 0.299 |
| CPU median classifier ms, batch 7 | 0.345 | 0.302 | 0.566 | 0.648 |

| Output ID and label | Phase 20 correct | Phase 21 correct |
|---|---:|---:|
| 0 hand_raising | 7/7 | 7/7 |
| 1 reading | 6/7 | 3/7 |
| 2 writing | 6/7 | 6/7 |
| 3 looking_forward | 5/32 | 24/32 |
| 4 standing | 11/13 | 8/13 |
| 5 turning_around | 24/32 | 27/32 |

Phase 21 gained 16.33 percentage points on six-class clips. Classifier storage fell 58.17%. The browser pose graph alone is still 13,250,236 bytes. Only the classifier convolution and dense layers use static per-channel weight INT8 QDQ. Inputs, geometric corrections and pose inference retain their original types. The smaller classifier was slower on this CPU. Timings use 25 warmups then 500 calls, with the same batch sizes on cached features.

### Data, training and evaluation

Downloaded 64 more six-frame excerpts from [Classroom Student Behaviors](https://www.kaggle.com/datasets/phamluhuynhmai/classroom-student-behaviors), 13 facing forward and 51 turning. Additional clips were restricted to ID1 and ID2, excluding validation/test recording prefixes and decoded-frame duplicates. Phase 20 validation and test clips were kept fixed. Training now includes 239 clips (45, 47, 47, 19, 15 and 66 in label order) plus 20,094 SCB matches. Validation includes 52 clips and 3,678 SCB rows. Quantization calibration used 768 training samples only. The first training launch preceded cache completion and was rerun after extraction.

Trained a small CNN and pose MLP for 14 epochs with balanced sampling, image augmentation and pose noise. Validation selected epoch 12 (zero-based). Raw quantization reduced accuracy. Validation selected a one-logit hand penalty when both wrist heights are at least −0.15 and a five-logit forward bonus for a visible centered nose above the shoulders and lowered wrists. The exact normalized thresholds are in phase21_select.py. Missing keypoints, side views and class overlap can invalidate these cues. Selected validation clip accuracy was 67.31%.

Clip results average six frame probabilities on the frozen Phase 20 pose and crop caches, with no confidence filtering. SCB measures classification on matched poses, excluding misses. These development tests have been inspected across iterations and the clips have one test subject. They do not establish live accuracy. Validate on new people and crowded scenes before deployment. The 90% at 30 FPS goal remains open.

### Integrated replay and Android preview

On 30 predecoded classroom frames after six warmups using the same 320-pixel Python YOLO engine, tracker and threshold, Phase 20 achieved 16.88 FPS and 6.8 accepted predictions per frame. Phase 21 achieved 17.30 FPS and 3.3 accepted predictions per frame. This short CPU replay is separate from Phase 20 DirectML measurements. The lower accepted count is a significant coverage regression. A 36-frame MP4 also passed through the Phase 21 analyzer with playback timeline output.

The SQ-Phase21 archive includes a self-contained web directory. Serve only that directory on trusted HTTPS for Android Chrome. On a desktop, run the following from the extracted archive and open http://localhost:8080. Select a local video and start at a 6 FPS limit. No frames are uploaded.

~~~powershell
python -m http.server 8080 --bind 127.0.0.1 --directory web
~~~

The preview requests WebGPU for the FP32 pose graph in a secure browser context. It retries with WebAssembly if initialization or inference fails. Append ?cpu=1 to force WASM. INT8 classification runs on WASM. The preview uses a 256-pixel long edge and at most 16 people without the Python tracker or smoothing. Desktop headless Chrome smoke tests reported seven boxes in both modes, 7.2 FPS forced WASM and 1.2 FPS WebGPU-requested over short startup-inclusive runs. GPU node placement and sustained acceleration are unverified. No physical Android device or SDK was available. This is a browser integration, not a native APK or NNAPI benchmark.

### Reproduction and checks

With the existing Phase 20 work directory, run fetch21.py from its parent after creating work/p21. It relies on work/p16/index.zip and work/run20/manifest.json. Then run phase21_data.py ROOT 1 (use -1 for CPU), phase21_train.py ROOT, phase21_quantize.py ROOT and phase21_select.py ROOT. ROOT denotes the work directory. Use the Phase 17 training dependencies and DirectML only for adapter 1 extraction. Outputs stay under run21. The supplied web assets use ONNX Runtime Web 1.22.0. See the archive results folder for confusion matrices, timing percentiles and the additional clip manifest. No classroom media is distributed.

The Python suite passed 81 tests with one local Redis skip. Original production checkpoint hashes were verified unchanged. Existing service consumers continue to use their original label contract.
