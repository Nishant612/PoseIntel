# Phase 13 | Visibility and temporal filtering

## Paired test

Phase 12 ran on the first 300 consecutive 640px-input frames from each local clip, without stride. Phase 13 replayed identical tracked boxes, joint coordinates and confidence values. A separate live decode smoke run exercised both paths on 12 frames per clip. No frame data is included in the report.

| Clip | Tracked observations | Partial | Insufficient | Predictions 12 / 13 | Interruptions 12 / 13 | Mean joint step in pixels 12 / 13 |
|---|---:|---:|---:|---:|---:|---:|
| Intel | 1,200 | 0 | 0 | 1,200 / 1,200 | 0 / 0 | 1.56 / 1.05 |
| ClassVision | 611 | 11 | 0 | 600 / 600 | 0 / 0 | 3.03 / 1.91 |
| Classroom | 2,100 | 706 | 17 | 675 / 636 | 18 / 17 | 2.79 / 1.77 |
| Combined | 3,911 | 717 | 17 | 2,475 / 2,436 | 18 / 17 | 2.43 / 1.56 |

Mean displacement decreased 35.6% over 25,909 consecutive visible joint pairs on eligible tracks, measured in original image pixels. This mixes natural movement with jitter. Response lag and motion accuracy require annotated data. An interruption is a prediction followed by no output while the same track is still present. Changes compare successive emitted labels per ID, including across gaps. Both versions had two changes. Coverage fell from 63.3% to 62.3%. The filter suppressed all 17 predictions on insufficient observations and emitted a net 22 fewer elsewhere. The visibility categories are heuristic and do not establish true occlusion or improved classifier accuracy.

## Behavior

Ordered ByteTrack engines with SQ's classifier use the new filter. Scores combine nose (20%), shoulders (30%), elbows (20%) and wrists (30%). Missing joints contribute zero. Missing evidence with more than 45% box coverage by another track reduces the score by 15%. Scores below 0.35 or two missing shoulders cause abstention. Other incomplete observations and scores below 0.75 are partial. Missing coordinates stay missing. Both wrists absent blocks hand-dependent outputs.

Visible coordinates use confidence and displacement to determine smoothing. The full class distribution is averaged with a visibility-dependent weight. The reported confidence belongs to the selected class. Changing an established label takes two consecutive eligible predictions. No label is emitted while waiting. Three consecutive missing or insufficient updates expire history. Reconnect resets everything. Timing depends on processed frames. Quality remains available in engine.pose_filter.quality. The external API represents abstention by omission. Existing single-image, custom detector and legacy voting paths remain available.

## Reproduce

Run from Posture Detection. The benchmark compares both policies using one tracker. The pixel displacement analysis used a separate local replay of consecutive visible joints.

~~~powershell
$w = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B benchmark_phase13.py "$w\intel.mp4" "$w\classvision.mp4" "$w\classroom.mp4" --frames 300
~~~

To return to Phase 12 use --legacy-smoothing on src/Inference.py or Settings(adaptive=False). The Python suite with .phase9deps passed 48 tests. One local Redis lease test skipped. Controlled tests cover overlap, wrist masks, recovery, isolation, confidence and transition confirmation. Classifier checkpoint and four legacy training hashes matched Phase 12. No deployment, live RTSP load test or classifier retraining was performed. Evaluate threshold sensitivity and annotated action timing before rollout.
