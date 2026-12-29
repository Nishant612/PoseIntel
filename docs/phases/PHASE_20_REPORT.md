# SQ Phase 20 | Mobile classroom preview

Keep Phase 19 and production unchanged. This experimental six-way model is suitable for measuring device cost and finding labeling problems. It misses most facing-forward examples. No paired 90% accuracy at 30 FPS on a phone or live classroom has been demonstrated.

## Run the preview

Extract SQ-Phase20.zip. Serve only the web folder as static files on a trusted local network. On the same computer run the following from the extracted directory and open http://localhost:8080. For a phone, use a trusted local static server accessible from that device. The page needs WebAssembly SIMD and a supported video codec.

    python -m http.server 8080 --bind 127.0.0.1 --directory web

Choose a local classroom video and press Start. Try a 6 FPS cap first on phones. The preview reads a local file and uses bundled ONNX Runtime Web 1.22.0 with one WASM thread. No upload, camera permission, telemetry or cloud inference. It uses a 256-pixel long edge, up to 16 boxes, single-frame scores, canvas resampling and an illustrative 0.70 uncertainty gate. This is a separate preview, without ByteTrack or the Python smoothing. Accuracy at 256 is unverified. Desktop headless Chrome at a 390 px viewport showed 7.3 processed FPS after four seconds on classroom.mp4, versus 2.9 with a square 320 input. Both snapshots reported seven boxes. This short smoke test does not measure phone performance, sustained heat or power.

## Findings

| Metric | Phase 19 recovery | Phase 20 selected |
|---|---:|---:|
| SCB matched person accuracy, 4,125 rows | 72.44% | 75.05% |
| SCB macro F1 across three supported labels | 0.6513 | 0.6225 |
| Original 21 six-frame clips | 21/21 | 19/21 |
| Expanded 98 clips | unsupported | 59/98 |
| Classifier including visual encoder | 4,633,176 bytes | 101,585 bytes |
| Total including shared FP32 pose | 17,883,412 bytes | 13,351,821 bytes |

SCB uses frozen Phase 14 person matches and cached boxes, with full six-way competition for Phase 20. It excludes detector misses. Reading dominates with 2,796 rows. Hand raising recall was 187/568, reading 2,503/2,796 and writing 406/761. The higher top-1 score comes with lower class balance. Phase 19 used its 512 endpoint with temporal history on the 21 clips. Phase 20 used the largest score-weighted person at 320, averaging six softmax vectors. These are unfiltered pipeline comparisons with different processing. Neither the live EMA nor the browser was accuracy-tested. The earlier reported 88–92% has no matched six-class protocol here.

Expanded clip correct counts were 7/7 hand raising, 6/7 reading, 6/7 writing, 5/32 looking forward, 11/13 standing and 24/32 turning around. Macro F1 was 0.6504. 22 forward examples became reading. Labels may co-occur and the six-way model cannot represent that. Do not infer attention or mental state. Collect independent crowded multi-label clips, especially facing forward and partially hidden arms, with an unknown class before deployment.

## Speed

Each cell shows Phase 19 at 512 followed by Phase 20 at 320. Each run processed 60 consecutive predecoded frames after six warmup frames, one camera, tracking and classification included, no frame skipping. Disk, capture, RTSP and display excluded.

| Clip | CPU FPS | AMD DirectML adapter 1 FPS | Mean scored tracks, both |
|---|---:|---:|---:|
| classroom | 9.75 → 20.61 | 23.89 → 35.27 | 7 |
| classvision | 10.69 → 22.76 | 31.08 → 50.41 | 2 |
| intel | 11.24 → 19.90 | 33.25 → 52.82 | 4 |

Counts alone cannot establish person recall. Timing is hardware and load dependent. See bench JSON for 416 results and latency. Phase 20 removes the MobileNet encoder and recurrent head, uses 32×32 RGB plus 28 pose features and a small CNN/MLP. The shared 13.25 MB pose detector still dominates. Reducing its long edge from 512 to 320 reduces nominal square pixels by 61%.

## Data and model selection

* [Classroom Student Behaviors](https://www.kaggle.com/datasets/phamluhuynhmai/classroom-student-behaviors) supplied 284 additional six-frame excerpts of 302 requested. 18 range downloads failed. The split manifest lists actual paths and classes. Reused Phase 16 split and Phase 17 training clips. Reserve ID4 for test, ID3 for validation and ID1/2 for training, excluding recording prefixes and decoded frame hashes found in earlier partitions in that order. Train/validation/test used 175/52/98 clips, including 36/35/77 new clips. Only six forward clips survived for training. All 588 test frames yielded poses. One test subject and repeated scenes limit generalization.
* SCB activity training reused 20,094 training and 3,678 validation matches. Extra activity classes came from a different domain, so background shortcuts remain possible. Cached boxes are used only to extract the small RGB tiles.
* [SCB BowTurnHead](https://huggingface.co/datasets/wintonYF/SCB-Dataset/tree/main/SCB_BowTurnHead_20250509) supplied 2,412 additional images. SHA256 a0fdd6637fb286cbc5d3de83c09f4143686eab0da4d92e4d8007b6b14b3ca828. Separate gradient descriptor and logistic regression on annotated boxes only, after filename prefix and image hash exclusions. Validation 67.31% accuracy and 66.58% balanced accuracy over 3,753 boxes after 12,364 training boxes. No neutral class. Kept separate from live activity inference.
* Initial CNN scored 72.41% SCB and 52.04% expanded. Brightness, crop reflection, pose noise and increased clip sampling yielded 74.33% and 48.98%. A validation-selected two-logit penalty for hand raising when neither wrist is above minus 0.25 shoulder widths improved these to 75.05% and 60.20%. Missing wrists are encoded as zero, so occlusion may suppress genuine raises. Selection used SCB validation accuracy plus 0.4 times clip validation macro F1. Earlier test errors informed follow-up experiments. Treat these as development estimates pending a fresh independent test. Matrices in JSON use missing prediction first, then the six classes in the order above.

## SQ integration

Use the existing Phase 19 environment plus training dependencies. From Posture Detection import phase20_runtime.Mobile and pass the extracted web directory containing pose.onnx and candidate.onnx. Default device -1 is CPU. Use device 1 only on the tested DirectML adapter. Call sample with a camera-to-BGR-frame dictionary and a monotonic timestamp in seconds. It caps analysis at 12 Hz by default, drops excess input, resets after gaps over a second and returns fresh per-track scores. Call reset on disconnect. The update method processes all frames. Python uses the existing tracker and occlusion checks, with 40% weight on the newest prediction. No event writes.

For offline reproduction use the existing SQ data root with scb.zip, run14, visual15, run16, run19, features16/17, p16/17, the three benchmark clips and p20 archives. Source media are excluded. Run these scripts with the root as the first argument, in order. Each writes under run20 only.

    python phase20_data.py ROOT
    python phase20_clips.py ROOT -1
    python phase20_train.py ROOT --baseline
    python phase20_train.py ROOT
    python phase20_select.py ROOT
    python phase20_orientation.py ROOT

Copy run19/pose.onnx into run20 before running python phase20_bench.py ROOT -1. Use 1 instead of -1 for the original DirectML clip extraction and GPU benchmark. ONNX export checked against Torch and the final graph reproduced validation predictions. Browser assets are included in the archive. Respect upstream dataset, YOLO and runtime licenses.

Regression suite 79 passed, one skipped because local Redis was unavailable. Existing checkpoint and Phase 19 graph hashes verified unchanged. No production configuration changes.
