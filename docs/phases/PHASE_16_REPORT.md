# SQ Phase 16 | Supervised temporal classifier

## Decision

Keep production unchanged. The supervised GRU improved SCB test results when combined with Phase 15. Its independent clip test is small, and the history-only benefit is modest. The clip-only GRU result without Phase 15 blending was 66.67% accuracy and 0.556 macro F1. The 95.24% result below belongs to the combined model.

| Paired observations | Phase 15 accuracy | Phase 16 accuracy | Phase 15 macro F1 | Phase 16 macro F1 |
|---|---:|---:|---:|---:|
| SCB validation, 3,678 | 66.64% | 68.08% | .6393 | .6385 |
| SCB validation with history, 1,656 | 66.30% | 69.50% | .5929 | .5900 |
| New clip validation, 17 | 64.71% | 82.35% | .6071 | .7905 |
| SCB test, 4,125 | 68.41% | 69.72% | .6425 | .6512 |
| SCB test with history, 1,069 | 69.32% | 74.37% | .6664 | .7070 |
| New clip test, 21 | 85.71% | 95.24% | .8503 | .9521 |

Both models were scored on identical endpoints. On SCB with history, correct reading predictions rose from 514 to 578. Correct hand raises fell from 45 to 43 and correct writing fell from 182 to 174. That yielded 54 more correct predictions overall. On the new balanced test the combined model correctly classified 7/7 hand raises, 7/7 reading and 6/7 writing. The SCB test set was previously seen in development.

## Data and training

Downloaded labeled RGB frame sequences from [Classroom Student Behaviors by phamluhuynhmai](https://www.kaggle.com/datasets/phamluhuynhmai/classroom-student-behaviors). This archive distributes ordered PNGs. The training run used 84 six-frame excerpts near action centers (504 frames). An initial exploratory download of 55 early excerpts was unused. Folder labels Raising_Hand, Reading and Writting map to the Phase 15 classes in that order. Each excerpt has one action target, with no assumption of a label change at an exact frame. No video or raw image data is redistributed. Check upstream terms before reuse.

ID1 and ID2 supplied training excerpts, ID3 validation and ID4 testing. Recording codes and exact frame hashes conflicting across splits were removed from the lower-priority split, with test reserved first. This left 32 train, 17 validation and 21 test excerpts after 14 exclusions. Folder IDs do not establish physical identity or classroom independence. The separate Phase 15 external evaluation archive was excluded. See sources.csv for exact archive paths and selection.

The SCB split, frozen MLP, MobileNet features and hybrid baseline were preserved. Both stored validation and test outputs were reproduced within tolerance. SCB uses consecutive, unambiguous pose matches with up to six observations. The new cropped clips use the highest confidence-weighted area pose with a visible shoulder. SCB histories are approximate. The 676 training sequences plus 32 labeled excerpts gave 11 hand raises, 77 reading and 620 writing targets. Training used inverse square root class weighting and label smoothing. Each GRU step takes 192 frozen features plus their differences. A 64-unit projection feeds a 48-unit GRU and three-class head. Validation selected epoch 2 and 50% supervised probability weight by average macro F1 on SCB histories and new validation clips. Without history, Phase 15 is returned unchanged.

Repeating the endpoint in the supervised branch while holding Phase 15 fixed yielded 73.62% accuracy and .6883 macro F1 on SCB histories versus 74.37% and .7070 with real history. Both versions got 20/21 new excerpts correct. This control isolates the added branch and does not remove Phase 15's own temporal input. Test on more independent classrooms, particularly writing and hand-raise transitions, before deployment.

## Local use

From SQ's Posture Detection directory with Phase 15 dependencies and existing caches, use fresh output names for training. The bundle supplements the SQ checkout. The checkpoint depends on the Phase 15 hybrid and MobileNet weights.

~~~powershell
$w = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B phase16_preview.py "$w\run15\scb_hybrid.pt" "$w\p15\mobile.pth" "$w\run16\supervised_gru.pt" "$w\intel.mp4" --frames 30
python -B phase16_train.py $w "$w\run16-repeat"
python -B phase16_control.py $w "$w\run16-repeat"
~~~

The extractor reads p16/mid000.zip through mid083.zip and writes features16. The completed run uses run16. The preview is opt-in and emits aggregate console counts only. Three 12-frame smoke runs emitted 156 predictions including 143 using history. The SQ suite passed 62 tests, with one local Redis lease test skipped. SHA-256 digests of the production, Phase 14 and Phase 15 model files matched their starting values. No live service was redeployed.

