# SQ Phase 19 | AMD acceleration and accuracy recovery

## Recommendation

Use the opt-in DirectML preview with the existing Phase 18 head for staging. Keep the production service unchanged. The three supported labels are hand raising, reading and writing. None covers sitting quietly facing forward. The experimental recovery head increased overall SCB accuracy but did not improve macro F1 and produced additional unsupported labels on the opening scene. Keep the confidence gate at 0.70 and collect an explicitly labeled other/unknown class before promotion.

## Accuracy

The candidate uses the frozen Phase 18 embedding and probability sequence, adding a learned linear classifier over the current and time-averaged embeddings. It was trained on the original 20,094 SCB training observations. Validation selected one epoch, no inverse class weighting and an 80% linear contribution using the mean of accuracy and macro F1. No external test frames were used to fit it. These are reused benchmarks. They do not establish generalization to new classrooms.

| SCB observations | Phase 18 accuracy | Candidate accuracy | Phase 18 macro F1 | Candidate macro F1 |
|---|---:|---:|---:|---:|
| Validation, 3,678 | 67.65% | 71.23% | .6164 | .6474 |
| Test, 4,125 | 70.50% | 72.44% | .6516 | .6513 |
| Test with history, 1,069 | 77.36% | 77.83% | .7234 | .7155 |

The SCB comparison uses cached matched poses. At the 0.70 threshold coverage increased from 45.31% to 58.25%, with accepted accuracy moving from 81.33% to 81.11%. The controlled six-frame 512px video endpoint test produced 20/21 correct for the Phase 18 baseline and 21/21 for the candidate before abstention. Accepted counts were 16 and 15. The extra correct top label had confidence 0.534 and would have been withheld. The 416px cached protocol gave 19/21 and 20/21 respectively. These 21 short excerpts are too few to certify 90% accuracy. No paired 90%-at-30-FPS result was established on representative labeled live video.

## ClassVision diagnostic

The original RTSP test loops the first 120 frames. Visual inspection showed two seated people facing forward at the start. Later frames show a book and other movements. We reset tracking between three 120-frame windows and compared original video with 640x360 JPEG quality 75, matching the RTSP preparation. The native 3:2 source is stretched to 16:9 in that fixture, so geometry and compression are confounded.

| Window | Baseline accepted | Candidate accepted |
|---|---:|---:|
| Opening native | 0/240 | 0/240 |
| Opening resized JPEG | 1/240 | 24/240 |
| Later book window native | 54/240 | 180/240 |
| Later book window resized JPEG | 85/240 | 202/240 |

Both people were detected throughout the opening. The camera is functioning. Low confidence appears related to missing label coverage and input representation. The 24 candidate acceptances on the resized opening all predicted reading despite no clear reading evidence. No frame-level ground truth is available for this video. Higher acceptance is not evidence of correct behavior. Native aspect ratio and a separate negative-class evaluation are priorities.

## Performance

The PC exposed two AMD Radeon adapters. The initial static pose graph probe recorded DirectML execution on both and identified adapter index 1 as faster. A fixed shape and batch cache limits each GPU graph family to six sessions. The temporal head stays on CPU. One serialized worker owns independent per-camera histories. Adapter numbers can change between machines.

The paired benchmark used 60 timed rounds after eight warm-ups, decoded all frames at 512px target size and kept the Phase 18 classifier unchanged. It used the same DirectML package with the CPU provider explicitly selected for the baseline. All 1,680 matched track top labels agreed. Tests were short sequential runs.

| Cameras | CPU FPS per camera | GPU FPS per camera | GPU with prefetch | Prefetch and candidate |
|---|---:|---:|---:|---:|
| 1 | 12.25 | 27.19 | 34.85 | 31.12 |
| 2 | 5.98 | 14.07 | — | — |
| 3 | 4.02 | 10.85 | 12.03 | 11.16 |

Prefetch used 120 timed consecutive frames after 12 warm-up frames, one in-flight decoder job per camera and three OpenCV threads. No frames were skipped. With the candidate, single-camera p95 processing interval was 35.5 ms, so the mean does not guarantee every frame met a 33.3 ms budget. These measurements exclude dashboard rendering and publishing.

## Live loopback

RTSP used the same local classroom recordings over TCP, each sent at 30 FPS as resized JPEG. Only the latest frame was retained. No deliberate adaptive sampling was used. Three-camera results over 30 seconds averaged 4.99 FPS per camera on CPU with Phase 18 and 16.06 on GPU with the candidate. Corresponding p95 decode-to-result times were 240 ms and 98 ms. An interrupted run was discarded and rerun. The initial single-camera GPU trial had an input timing anomaly and was excluded from the sustained result.

A separate single-camera trial warmed the GPU before starting the sender, settled the stream and enforced a 30 ± 0.2 FPS input check. It processed 1,801 of 1,801 frames over 60.02 seconds, averaging 30.005 FPS with zero superseded frames and p95 29.95 ms. This was the Intel clip with the candidate head. These frames lack behavior labels. No physical cameras, remote network faults, sustained thermal soak or dashboard latency were tested. Session creation can delay first results. The installed three-file preview smoke test processed 28, 29 and 28 frames in its first ten seconds including initialization. The third camera abstained on all 56 observations.

## Run locally and roll back

The ZIP includes the existing pose, encoder and head graphs plus recovery.onnx. Extract together. Use the current SQ Posture Detection checkout. requirements-phase19.txt is for a separate Windows environment. Do not install both CPU and DirectML ONNX Runtime packages into the same environment. The verified local overlay uses ONNX Runtime DirectML 1.24.4. Use --device -1 for CPU. A missing requested GPU fails explicitly. The preview does not publish to the running service. Stop it to return to the existing workflow.

~~~powershell
$w = "$HOME\Documents\Codex\2026-12-28\in\work"
$env:PYTHONPATH = "$w\dml19;$w\deps17;$PWD;$PWD\..\.phase9deps"
python -B phase19_preview.py "$w\run19" cameras.example.json --device 1 --seconds 60
~~~

Add --recovery for the new candidate, or --adaptive for motion-aware sampling. The CPU and GPU benchmark scripts expect earlier phase work folders and write new result files exclusively. Use a separate output copy for reruns. The original classifier, pose checkpoint and Phase 18 graph hashes were unchanged. The suite passed 73 tests with one local Redis lease integration skip. No database, backend or dashboard changes were made.
