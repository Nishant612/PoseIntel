# Phase 1 report | 18 December 2026

**Accepted for the single-video scope.** Inspected upstream b7881af, repaired the missing FPS configuration, separated the inference stages, and exercised both bundled models without retraining.

## Changes

- Root README.md, AGENTS.md, .gitignore and pytest.ini provide setup and project guidance. docs contains the audit, architecture, implementation plan, progress, decisions, benchmark notes, raw JSON and this report.
- Under Posture Detection, config.py, requirement.txt, requirements-dev.txt and constraints-benchmark.txt define defaults and dependencies.
- src/Inference.py orchestrates OpenCV. src/engine.py provides typed settings and injected inference. src/Keypoints.py shares masking with offline extraction. src/classification.py shares the MLP with src/Train.py. src/tracking.py and src/visualization.py preserve the vote and rendering behavior. FeatureExtraction.py is unchanged.
- tests/test_pipeline.py exercises critical components. benchmark.py compares sampled frames with display and disk writing disabled.

## Verification

From Posture Detection after [setup](../../README.md) run

```powershell
python -B -m pytest -q -p no:cacheprovider
python -B src/Inference.py --headless --output output/demo.local.mp4
python -B benchmark.py local.json
```

| Gate | Evidence | Status |
|---|---|---|
| Repository audit | [Original import failure, dependencies and model contracts](../AUDIT.md) | Pass |
| Modular inference | [Architecture](../ARCHITECTURE.md) and [compatibility decisions](../DECISIONS.md) | Pass |
| Critical tests | 11 passed in 15.72 s from application folder and 13.61 s from root. Includes real model smoke test, features, masking, votes, validation, failure cleanup and weights. | Pass |
| Baseline and parity | [Reproduction and raw data](../BENCHMARKS.md). CPU 15.40 vs 14.92 sampled FPS. All frame counts and raw annotation hashes matched between runs. | Pass |
| Video pipeline | Headless CLI read 365 frames. OpenCV decoded 364 output frames at 29.998 FPS, consistent with legacy stride 2. | Pass |

No existing test suite was present. Dependency resolution passed an offline pip dry run against installed packages. A clean environment install, GUI, CUDA, accuracy, persistent identity, coverage percentage and concurrent streams were not verified. Slot histories can mix after reorder. The original baseline required a source-FPS shim. No speedup is claimed.

Recommended next phase is the backend and database foundation. Stop here pending a separate request.
