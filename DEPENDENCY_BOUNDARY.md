# Dependency boundary

Component: `processor-worker`
Canonical repository: `Seemorghdev/edge-evidence-platform`
Canonical commit: `b896509469ba520875b5b61d331baf4cb50213a4`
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
- `packages/agent_contracts/__init__.py`
- `packages/agent_contracts/canonical.py`
- `packages/agent_contracts/model.py`
- `packages/agent_contracts/policy.py`
- `packages/agent_contracts/processor.py`
- `packages/agent_contracts/replication.py`
- `packages/processing/__init__.py`
- `packages/processing/fingerprint.py`

## Standalone support canonical files

- `packages/database/__init__.py`
- `packages/database/migrations.py`
- `packages/database/replication_target_migration_v10.py`
- `tests/unit/test_processor_pilot.py`
- `tests/unit/test_processor_worker.py`

## External prerequisites

- `ffmpeg`
- `ffprobe`

The standalone repository is a generated projection. Its source boundary is
reviewed in the canonical monorepo; direct source edits here are not authoritative.
