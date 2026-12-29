## Phase 22 — website posture detection

Open **Video library → Local posture preview** in the dashboard. Choose a local video and press Start. The preview runs in a separate tab at /posture/index.html. The browser loads bundled ONNX Runtime Web and model files from the site. It does not upload the selected video or save predictions. The dashboard link and static files are included in the dashboard container build. The existing recording analysis, API, database, Python defaults and checkpoints are unchanged.

**Auto is the default.** It uses a 256-pixel long edge for landscape video and 224 otherwise. Choose Crowded if people are missed, or Fast if playback lags. The FPS limit caps analysis attempts. The displayed FPS counts processed frames. The preview samples the current frame, skips duplicate timestamps and draws up to 16 boxes. These are single-frame estimates. Six-frame averaging below is an evaluation method only.

### Measured results

| Website mode | Correct clips | Clip accuracy | Frame accuracy | Classroom FPS | Mean boxes per frame |
|---|---:|---:|---:|---:|---:|
| Phase 21 at 256 | 65/98 | 66.33% | 65.14% | 8.23 | 7.00 |
| Phase 22 Auto | 86/98 | 87.76% | 87.76% | 8.03 | 7.00 |
| Phase 22 Fast at 224 | 86/98 | 87.76% | 87.76% | 11.10 | 4.06 |
| Phase 22 Crowded at 256 | 87/98 | 88.78% | 88.10% | Same input size as Auto on this replay | 7.00 |

Auto improved by 21.43 percentage points over the rerun of the Phase 21 website. The previously published Phase 21 score of 76.53% used a different 320-pixel cached Python protocol. On that same cached protocol the Phase 22 rules scored 89/98 (90.82%). On the larger SCB test of 4,125 matched poses, accuracy **fell from 70.74% to 68.58%**. The 80% goal was met on these short clips only. Do not assume 80% accuracy across classrooms or 30 FPS on phones.

| Correct clips by label | Phase 21 web | Phase 22 Auto |
|---|---:|---:|
| Hand raising | 7/7 | 7/7 |
| Reading | 3/7 | 7/7 |
| Writing | 5/7 | 6/7 |
| Facing forward | 25/32 | 31/32 |
| Standing | 4/13 | 12/13 |
| Turning around | 21/32 | 23/32 |

### How the comparison was run

- Accuracy used 98 existing held-out six-frame excerpts (588 frames) from Classroom Student Behaviors. Chrome ran the actual canvas, YOLO and pose preprocessing at both resolutions. Evaluation used the highest-scoring eligible person, replayed the crops and pose features through WASM heads in batches of 12, and averaged probabilities per clip before thresholding. Auto used original frame orientation. The 52 validation clips were used for rule selection and temperature fitting. The test set has one held-out subject and was reused across development phases. It is not an independent deployment audit.
- Speed used a separate unlabeled seven-person classroom video in desktop headless Chrome at a 390-pixel viewport. WASM CPU, 30 FPS limit, 2.6 seconds of warmup and approximately 7.5 seconds timed. The runs completed 62, 61 and 84 predictions for Phase 21, Auto and Fast respectively. Crowded uses the identical 256 path as Auto on this landscape video. Counts are boxes, not verified person recall. Fast reduced computation but missed people. No combined live accuracy and speed guarantee was established.
- Phase 22 keeps the YOLO weights unchanged. It reduces input pixels in Fast mode, combines Phase 21 INT8 and Phase 20 classifier scores for reading and writing, and adjusts logits using normalized wrist height, visible nose position and shoulder geometry. There was no new neural-network training. Occluded joints and unusual seating can confuse these rules. No prediction establishes a person's attention or intent.
- Temperature scaling used T = 1.45, fitted on validation frame negative log likelihood. With the 0.70 display gate, Auto retained 79.93% of frames and was correct on 96.81% of those retained. Overall accuracy above includes uncertain frames. Before temperature scaling the corresponding figures were 88.78% and 93.30%. Ten-bin expected calibration error was 0.1178 for Phase 21 web and 0.0483 for Auto. Auto without scaling scored 0.0344, so scaling made the gate more conservative but worsened that held-out calibration measure.
- On Android browsers with WebGPU in a secure context, the page requests GPU pose execution. It falls back to WASM on failure or four consecutive pose runs above 180 ms in automatic mode. Use the CPU or GPU link to compare on a device. The heads use WASM. Physical Android acceleration, battery impact and native NNAPI were not tested. This website-only change adds no Android app.
- Verification passed for dashboard TypeScript, local Chrome video playback, mode changes, pause and 390-pixel layout. The Python posture suite passed 81 tests with one Redis-dependent skip. The dashboard container and physical Android devices were not tested.
