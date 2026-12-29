# SQ Phase 14 | SCB classifier comparison

## Decision

Keep the existing runtime. The MLP is the stronger offline candidate by validation macro F1. Its three observable labels and 28 inputs do not match the deployed four-label, 14-input classifier. Do not rename these weights to posture_classifier.pth. Neither candidate is a drop-in upgrade. The checkpoint and original four data files retained the Phase 11 SHA-256 hashes.

## Data and safeguards

Processed every image in the [SCB5 Handrise Read Write release](https://huggingface.co/datasets/wintonYF/SCB-Dataset/tree/main/SCB5-Handrise-Read-write-2024-9-17), SHA-256 46619af0c0dea011b09b8d50f4c0578420b881b5154e9d11f0447760193a208d. This release covers three classes. Other SCB tasks and video sequences are outside the experiment. Verify upstream rights before any external redistribution.

6,864 images, 47,372 annotations. Dense YOLOv8n pose at 960px and confidence 0.15. Phase 11 reciprocal box matching retained 27,900 annotations (58.9%). There were 15,130 unmatched, 4,081 ambiguous, 257 unusable and four malformed boxes. One duplicate image removed three matched rows. Scores apply only to matched poses. No manual ground-truth check of the automatic matches was performed.

The upstream partitions were pooled and regrouped before fitting. All 4,836 numeric-only files were restricted to training as a single unresolved source. Numbered sequences were grouped by normalized prefix. Exact decoded duplicates, 256-bit difference hashes within 32 bits, and grayscale scene similarities of at least 0.92 were linked transitively. All 28,218 scene links stayed within partitions. No group, decoded digest, image name or identical feature vector was shared across splits. The seeded assignment minimized class-count deviations from 70/15/15. Filename groups cannot certify person or classroom independence. Earlier pilots saw some imagery. Obtain a fresh independently annotated external test set before deployment.

| Partition | Groups | Hand raising | Reading | Writing | Total |
|---|---:|---:|---:|---:|---:|
| Train | 8 | 6,378 | 9,722 | 3,994 | 20,094 |
| Validation | 15 | 442 | 2,452 | 784 | 3,678 |
| Test | 16 | 568 | 2,796 | 761 | 4,125 |

Both classifiers use the same clipped 14 geometric features plus seven joint confidences and seven visibility flags. Training adds one mirrored copy per pose with random arm-joint masking on 35% of copies. Class weights and MLP normalization use training data only. Seed 14. The MLP uses 128 and 64 hidden units, LayerNorm, GELU, dropout and AdamW. XGBoost uses depth 5 histogram trees. Saved artifacts were reloaded and scored. Validation macro F1 selected epoch 27 and boosting round 285 before test scoring.

## Results

| Model | Validation accuracy | Validation macro F1 | Test accuracy | Test macro F1 | Hand F1 | Reading F1 | Writing F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| MLP | 67.56% | 0.641 | 66.16% | 0.622 | 0.587 | 0.727 | 0.552 |
| XGBoost | 62.56% | 0.609 | 62.91% | 0.596 | 0.569 | 0.694 | 0.525 |
| Always reading | 66.67% | 0.267 | 67.78% | 0.269 | 0 | 0.808 | 0 |

The MLP misclassified 708 reading poses as writing. Writing precision was 43.5% and recall 75.6%. Sequence 130 supplied 405 of 568 hand raises. Sequence 131 had only 18.4% MLP accuracy over 141 observations. Compare desk and hand context on independent sequences before promotion. The scores measure still-image classification, not temporal accuracy or changes relative to the production classifier.

## Reproduction

From Posture Detection install requirements-phase14.txt in a compatible Python environment. Run with fresh output paths. Extraction resumes existing records, so reuse an extraction folder only for this exact archive and model. A new training output directory is required.

~~~powershell
$w = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B phase14_extract.py "$w\scb.zip" "$w\scb14" --workers 2
python -B phase14_scenes.py "$w\scb.zip" "$w\scenes14-new.json"
python -B phase14_train.py "$w\scb14" "$w\scenes14-new.json" "$w\run14-new"
~~~

The completed local run uses scenes14.json and run14. The bundle includes the candidate files, split manifest, class counts, learning curves, test group scores, hashes, scripts and confusion matrices (rows true, columns predicted). Class order is hand_raising, reading, writing. Load the MLP using Candidate and the saved state, mean and scale. Use phase14_data.features for both candidates. Package versions appear in comparison.json.

The SQ Python suite passed 53 tests with one local Redis integration skip. No runtime, database, dashboard or deployment changes were made.
