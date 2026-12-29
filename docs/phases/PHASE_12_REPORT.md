# Phase 12 | ByteTrack and crowded classroom pose extraction

## Runtime behavior

Ordered video engines use one ByteTrack session per source. The shared YOLO model holds no track state. Session-local IDs start at 1, may repeat across cameras and reset on reconnect. The existing slot field carries this ID for video only. Single-image API requests and offline image extraction retain frame-local slots. A custom detector supplied directly to Engine continues to supply its own slots unless it is a YoloPose instance.

The detector sends candidate boxes at confidence 0.10. New tracks require 0.25. Lower-scoring detections can continue existing tracks. Empty frames advance the tracker. The 30-update lost-track buffer counts processed frames, not seconds. Expired track votes are pruned. New or unconfirmed detections can be suppressed. This does not establish identity across sessions. Existing confidence and voting semantics remain unchanged.

Use Python dependencies in requirement.txt including ultralytics 8.4.153 and lap 0.5.14. Both worker and ingestion build inputs now include lap. Rebuild containers before deploying. No running service was replaced.

## Reproduce locally

From Posture Detection in PowerShell, use fresh output names. The downloaded clips are local test inputs only. Do not redistribute without checking the original terms.

~~~powershell
$work = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B benchmark_phase12.py "$work\intel.mp4" "$work\classvision.mp4" "$work\classroom.mp4" --frames 100
python -B src/Inference.py --input "$work\intel.mp4" --output "$work\tracked.local.mp4" --headless --dense
python -B phase11.py prepare "$work\scb.zip" "$work\dense-repeat" --limit 360 --sequences --dense
~~~

Omit --dense for 640px input. Use --no-tracking on the file CLI or Settings(tracking=False) in Python for legacy frame slots. The dense file mode uses 960px with ByteTrack. The offline dense importer uses 960px with 0.15 detection confidence. Keep the Phase 11 group assignments fixed for paired classifier comparisons.

## Video checks

First 100 consecutive frames per file at 640px. Each row counts mutually unique consecutive box overlaps at IoU of at least 0.70. The original detector slot and ByteTrack ID are compared on the same tracked detections.

| Local clip and source | Observations | Pairs | Slot changes | ID changes |
|---|---:|---:|---:|---:|
| [intel.mp4](https://github.com/intel-iot-devkit/sample-videos/blob/master/classroom.mp4) | 400 | 396 | 20 | 0 |
| [classvision.mp4](https://github.com/Pranay-Rokade/ClassVision-ACAR/blob/HEAD/ml/test3.mp4) | 200 | 198 | 0 | 0 |
| [classroom.mp4](https://github.com/Prasannadevii/ai-based-student-attendance-detection-system/blob/HEAD/classroom.mp4) | 700 | 693 | 85 | 0 |

All 300 frames had multiple tracked people. This proxy excludes missing detections and ambiguous overlaps. It cannot measure IDF1 or prove identity preservation through crossings. A separate 960px full engine smoke check emitted 48, 24 and 23 estimates respectively over the first 12 frames per clip, with no duplicate IDs in a frame.

## Offline SCB comparison

Same 360 images and 3,311 person annotations. Matching rules unchanged.

| Outcome | Standard | Dense |
|---|---:|---:|
| Matched | 1,084 | 1,789 |
| Hand raising | 146 | 187 |
| Reading | 739 | 1,205 |
| Writing | 199 | 397 |
| Ambiguous | 232 | 398 |
| Unmatched | 1,993 | 1,120 |
| Unusable | 2 | 4 |

Coverage increased from 32.7% to 54.0%. Dense retained 1,050 prior matches, lost 34 and added 739. Matching coverage does not measure correctness or classification accuracy. Review dense matches before retraining. Camera latency under simultaneous load is unmeasured, so higher resolution remains optional.

## Verification and gaps

With .phase9deps on PYTHONPATH, python -B -m pytest -q -rs --disable-warnings passed 44 tests. The local Redis lease integration test skipped. Four added tests exercise detection order, weak recovery, empty frames, concurrent camera counters, expiry, reset and still-image compatibility. The classifier and four legacy training files retained their Phase 11 SHA-256 values. Docker builds, live RTSP, long occlusions and annotated identity evaluation remain unverified. No model was trained.
