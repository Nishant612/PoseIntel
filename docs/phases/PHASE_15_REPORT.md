# Phase 15 | Offline classroom behavior recognition

Keep the deployed model unchanged. On the frozen SCB test set the hybrid gained 2.25 accuracy points over the Phase 14 MLP. Most of the improvement came from person-crop features. Validation did not improve, SCB writing F1 decreased and the incremental benefit of temporal prediction was small. Neither checkpoint is compatible with the four-class production interface.

## Evaluation

Each cell shows accuracy / macro F1. Predictions use argmax on matched people, without the deployed confidence threshold. The frame model combines the pose MLP and MobileNet. The hybrid adds a GRU where history exists.

| Sample | Phase 14 MLP | Frame model | Hybrid |
|---|---|---|---|
| SCB validation, 3,678 | .6756 / .6406 | .6667 / .6386 | .6664 / .6393 |
| SCB test, 4,125 | .6616 / .6220 | .6841 / .6423 | .6841 / .6425 |
| SCB test with history, 1,069 | .6670 / .6257 | .6932 / .6661 | .6932 / .6664 |
| External, 571 | .4974 / .4552 | .5622 / .5683 | .5639 / .5722 |
| External with history, 389 | .4730 / .4521 | .5578 / .5886 | .5604 / .5957 |

| Class F1 | SCB baseline | SCB hybrid | External baseline | External hybrid |
|---|---:|---:|---:|---:|
| Hand raising | .587 | .642 | .493 | .603 |
| Reading | .727 | .754 | .619 | .602 |
| Writing | .552 | .531 | .254 | .511 |

The comparison reloaded Phase 14 weights and checked both saved validation and test probabilities and labels. Prior phases used this test set, so it is a paired benchmark. Source independence remains uncertain. The downloaded [Classroom Student Engagement Dataset by mustafaxgm](https://www.kaggle.com/datasets/mustafaxgm/classroom-student-engagement-dataset) was reserved for evaluation. Its 481 JPGs yielded 690 relevant boxes, 571 matches, 114 misses and 5 ambiguous cases. Only 24 matches were hand raises. We mapped handrise, read and write and ignored the other five labels for scoring. No images from this dataset are bundled. Kaggle lists CC BY-NC 4.0 and the Roboflow export says Private. Confirm permissions before further use. No cross-dataset person identity verification was available.

## Training

The frozen Phase 14 pose MLP produces 64 features. A frozen ImageNet MobileNetV3 Small encodes padded YOLO person crops at 128x128. Download [official weights](https://download.pytorch.org/models/mobilenet_v3_small-047dcff4.pth) as mobile.pth. SHA-256 047dcff4addef86ea5bc2eff13c9614dc11f47ab1160d0a71a25e7db994f4e1f. The train-only normalized 576 features feed a learned 128-dimensional projection. A class-weighted fusion head trained on 20,094 SCB observations selected epoch 4 by validation macro F1.

Temporal inputs use at most five previous observations, requiring consecutive numbered frames from the same source, box IoU at least .65 and no competing overlap above .40. This approximates continuity without verified identities or timestamps. Only 676 SCB training observations had history, including one hand raise. A 96-unit GRU therefore learned to predict the next visual embedding with smooth L1 loss over 16 epochs. It also used 1,235 overlapping unlabeled windows from the three Phase 12 clips sampled every third frame. Those clips are training inputs, not independent evaluation. No SAV behavior labels were used. Validation selected 10% predicted and 90% current visual embedding among 10%, 25%, 40%. Isolated frames use the frame model. This is feature prediction, not supervised temporal action recognition.

## Run locally

Use the SQ Posture Detection directory with Phase 14 dependencies and torchvision. The existing local work folder contains the Phase 14 run, extracted records, Phase 13 clip observations and the downloaded archives. The ZIP supplements the SQ checkout. Extract it to a new directory, then point the preview at its checkpoint. Use a fresh destination for retraining.

~~~powershell
$w = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B phase15_preview.py "$w\run15\scb_hybrid.pt" "$w\p15\mobile.pth" "$w\intel.mp4" --frames 30
python -B phase15_visual.py $w "$w\visual15-new"
python -B phase15_train.py $w "$w\run15-new"
~~~

The trainer reads the original visual15 cache and p15/clips.npz. To rebuild in a clean workspace, use visual15 as the extraction destination and run phase15_clips.py with the work root and p15/clips.npz as arguments. phase15_external.py reads run15 and p15/video.zip and writes its second argument as a new JSON report. The preview uses ByteTrack IDs with visibility filtering and prints only aggregates. It does not publish events. Testing 12 frames per clip emitted 156 outputs, 143 with history.

The regression suite passed 58 tests and skipped one local Redis integration test. The preview also passed a separate video smoke test. Production and Phase 14 model hashes were unchanged. No deployment or live throughput testing was done. Obtain diverse person-tracked labeled action sequences and measure temporal delay before promotion.
