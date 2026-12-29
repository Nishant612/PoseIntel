# Phase 11 | Offline person-level dataset pilot

## Reproduce

Run from Posture Detection in the existing Python environment. Use a fresh local directory outside Git. The original SQ classifier and training files are never destinations. Get the [SCB5 Handrise Read Write archive](https://huggingface.co/datasets/wintonYF/SCB-Dataset/tree/main/SCB5-Handrise-Read-write-2024-9-17) and verify SHA-256 46619af0c0dea011b09b8d50f4c0578420b881b5154e9d11f0447760193a208d. Check upstream rights before reuse or redistribution.

~~~powershell
$root = "$HOME\Documents\Codex\2026-12-28\in\work"
python -B phase11.py prepare "$root\scb.zip" "$root\new-pilot" --sequences --limit 360
python -B phase11.py assign "$root\new-pilot"
python -B phase11.py evaluate "$root\new-pilot" "$root\new-results" --sequences
~~~

The original local run uses pilot and verified under the same root. Remove --limit for all eligible sequence names. Each output must be new. For verified classroom splits, fill group and split in groups.csv and run evaluate without --sequences. Use train, validation and test. Keep all related clips, cameras, repeated people and sessions together under a common group. Never use a separate group per frame. Freeze the assignment before model selection. Reserve fresh independent data for future final testing.

## Annotation and split rules

The source YAML maps 0 to hand raising, 1 to reading and 2 to writing. These IDs are incompatible with production. Never replace the legacy arrays or checkpoint with these artifacts. The source annotations are per box. The person index is the annotation ordinal within an image, never a persistent identity. Inspect people.jsonl against the original local images before training. Compare box and pose_box, correct label errors and mark bad matches rejected in a new copy. Only matched records enter evaluation. No raw frames are exported.

The importer uses SQ's existing YOLO pose model and 14 features. It requires mutual best IoU of at least 0.50 and a margin of at least 0.10 in both directions. Score coverage separately from classifier quality. The pilot pooled the original image partitions for a new source-grouped benchmark. Only numeric prefix_frame names were eligible. Prefixes are provisional groups. Filename hashes determine sampling order. A seeded search over 2,000 group assignments minimizes class-share deviations from 70/15/15 without using predictions. The evaluator rejects group overlap, repeated observations, duplicate decoded frames, cross-split 256-bit difference hashes within 12 bits and incomplete class coverage. Similarity checks are approximate. They cannot prove room or participant independence.

## Results

360 images produced 3,311 annotations. 1,084 matched (32.7%), 1,993 were unmatched, 232 ambiguous and 2 unusable. The matches comprise 146 hand raises, 739 reading observations and 199 writing observations. The initial hash split omitted hand raising in test and was rejected before scoring.

| Partition | Groups | People observations | Accuracy | Macro F1 |
|---|---:|---:|---:|---:|
| Train | 19 | 768 | — | — |
| Validation | 4 | 143 | 40.56% | 0.366 |
| Test | 8 | 173 | 74.57% | 0.526 |

The nearest-centroid diagnostic uses training-only means and scales. Test F1 was 0.453 for hand raising, 0.859 for reading and 0.267 for writing. Always predicting reading achieves 79.19% test accuracy. Confusion matrices use true rows and predicted columns. The validation gap, low coverage and class imbalance preclude deployment claims. Neither pose accuracy nor temporal tracking was measured. No production retraining took place.

The default interpreter lacked Redis bindings. With the existing .phase9deps on PYTHONPATH, python -B -m pytest -q -rs --disable-warnings passed 40 tests. One lease integration test required local Redis and skipped. The checkpoint, both original NumPy arrays and both keypoint JSON files retained their original SHA-256 digests.

Open work includes verifying source provenance, checking matched and missed boxes manually, and obtaining independent classroom video for temporal evaluation. This phase does not modify runtime tracking or smoothing.
