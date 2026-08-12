# Dependency boundary

Component: `processor-worker`
Canonical repository: `Seemorghdev/edge-evidence-platform`
Canonical commit: `a447a5aba94b239d9bb6682c930df16084f1d1af`
Entry point: `apps.processor_worker.cli:main`

## Runtime canonical closure

- `apps/__init__.py`
- `apps/_cli.py`
- `apps/edge_agent/__init__.py`
- `apps/edge_agent/finalize.py`
- `apps/edge_agent/lock.py`
- `apps/edge_agent/migration_history.py`
- `apps/edge_agent/process.py`
- `apps/edge_agent/register.py`
- `apps/edge_agent/staging.py`
- `apps/edge_agent/verification.py`
- `apps/processor_worker/__init__.py`
- `apps/processor_worker/cli.py`
- `apps/processor_worker/worker.py`
- `packages/__init__.py`
- `packages/processing/__init__.py`
- `packages/processing/fingerprint.py`

## Standalone support canonical files

- `packages/database/__init__.py`
- `packages/database/migrations.py`
- `tests/unit/test_processor_worker.py`

## External prerequisites

- `ffmpeg`
- `ffprobe`

The standalone repository is a generated projection. Its source boundary is
reviewed in the canonical monorepo; direct source edits here are not authoritative.
