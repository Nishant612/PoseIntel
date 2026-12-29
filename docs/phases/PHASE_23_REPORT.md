# Phase 23 — Backend Git ignore

Added standalone backend ignore rules for dependencies, build/test output, environment files, logs and OS metadata. `.env.example` remains trackable; the rules do not exclude vendor code, model weights, training data or checkpoints.

## Verification

- `git check-ignore` confirmed `backend/.env`, `backend/node_modules/` and `backend/dist/` are ignored. `backend/.env.example` is explicitly unignored, and `backend/vendor/` remains visible to Git.
- Ran `python -B -m pytest` from `Posture Detection`: collection found 62 items, with 1 skipped and 4 collection errors. The errors are due to missing `redis` and `onnxruntime` modules; no tests ran to completion. Seven deprecation warnings were also reported.

## Acceptance gaps

The posture test suite could not complete in this environment. Install the project's existing Python test dependencies and rerun it before relying on suite-wide results. No remote GitHub push or hosted CI run was performed.
