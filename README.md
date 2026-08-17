# processor-worker

`processor-worker` is the standalone, bounded processing catch-up product exported
from `Seemorghdev/edge-evidence-platform` for Project03.

This repository is **generated**, not independently authored. Canonical source
changes happen in the private monorepo and are projected from one exact Git object.
The canonical source commit for this generated tree is
`b896509469ba520875b5b61d331baf4cb50213a4`.

## Project03 role

Project03 keeps capture authority, processing authority, and replication authority
separate. This worker owns only deterministic local processing catch-up:

1. inspect the existing SQLite/filesystem authority;
2. freeze the currently eligible raw-artifact snapshot;
3. process only that bounded snapshot;
4. verify or adopt the deterministic derived output and lineage;
5. return a machine-readable summary.

It does not capture media, schedule future work, run as a daemon, publish events,
replicate evidence, provision infrastructure, expose an operator API, or create a
second source of truth.

## Authority and state transitions

The existing SQLite ledger and spool remain authoritative. The worker does not
invent queue state.

- `MISSING` means an eligible raw artifact has no deterministic processing job.
- `PREPARED` means the deterministic job exists and is safe to resume.
- `COMPLETE` means the derived metadata artifact and one-parent lineage are
  committed and verified.
- Shared spool-lock contention is returned as `deferred`; capture keeps authority
  and a later bounded invocation may catch up.

The deterministic identity tuple is frozen by the canonical implementation:
input artifact, processor name/version, output contract, and canonical parameter
hash. Exact retries do not create duplicate jobs or outputs.

## Install and run once

Python 3.12 or newer is required. Runtime Python dependencies are intentionally
empty. `ffprobe` is required for real-media verification; the reference demo also
uses `ffmpeg` to generate local synthetic input.

```text
python -m pip install -e '.[dev]'
processor-worker run --database PATH --spool-root PATH
```

A successful invocation emits one compact JSON object with the frozen fields:

```text
status
snapshot_eligible
already_complete
prepared_resumed
newly_completed
deferred
remaining
```

Errors are emitted as a path-neutral `status`/`finding` object on stderr.

## Standalone acceptance demo

```text
python demo/run_demo.py
```

The demo creates only temporary local SQLite and spool state, migrates a fresh
authority database through schema version 10, generates one synthetic MP4, and
invokes the real exported CLI twice. Its final compact JSON receipt records:

- the initial `MISSING` backlog;
- the first bounded catch-up summary;
- output digest, manifest digest, frozen contract, and lineage verification;
- the exact second-run no-op;
- zero remaining work.

The receipt uses proof class `standalone_synthetic_processing`. It proves the
exported worker contract locally; it does not claim physical-camera, deployment,
or production-scheduling evidence. Temporary paths and machine-specific details
are not included in the receipt.

## Bounded-agent contract surface

The generated package includes `packages.agent_contracts`, the accepted
framework-neutral contract library for typed observations, deterministic
classifications, bounded proposals, mutation-policy decisions, verification
outcomes, and structured receipts.

The exported processor example is model-free and read-only. It constructs a typed
backlog observation, derives the deterministic classification and proposal, and
produces a `read-only-complete` receipt. It does not execute `processor-worker`,
write SQLite, mutate the spool, schedule work, call a model provider, or create a
second authority surface.

```text
python -m pytest -q tests/test_agent_contracts.py
```

Worker execution remains forbidden in Wave C. The future successor row is represented
only as typed policy data requiring explicit owner approval; no executor or invocation
adapter is included in this product.

## Optional read-only processor pilot

The conditional Wave C pilot is a separate installable distribution under
`optional/processor-pilot/`. The mandatory base installation does not contain
`apps.processor_pilot` and does not expose a `processor-pilot` command.

Opt in only after installing the mandatory worker product:

```text
python -m pip install -e './optional/processor-pilot'
processor-pilot \
  --database PATH \
  --canonical-commit b896509469ba520875b5b61d331baf4cb50213a4
python demo/run_pilot_demo.py
```

The pilot has one live capability: a typed read-only `inspect()` over the existing
processor authority. It performs `inspect → classify → explain → propose` and
terminates at `read-only-complete`. It never invokes the worker, executes a proposal,
writes SQLite, mutates the spool, schedules work, calls a model provider, or creates
background autonomy.

The live adapter fails closed unless it observes the exact canonical schema-10
migration history. Schema 8, schema 9, malformed history, and unavailable authority
do not produce receipts. The observed schema version is included in the semantic
snapshot and authority reference.

The generated base distribution exposes its immutable canonical commit through
`apps.processor_worker.provenance`. Before any inspection, the pilot requires that
this base-product commit, the commit embedded in the pilot source, and the supplied
commit are identical. A well-formed mismatch fails before the read tool is called and
cannot produce an observation or receipt.

The no-side-effect proof compares the complete containing-directory inventory before
and after inspection, including possible SQLite journal, WAL, and shared-memory
sidecars.

## Packaging boundary

The export contains the real worker and the minimum canonical dependency closure it
needs, including the schema-v10 migration module imported by the database migration
runner. It does not include deployment roots, infrastructure, acceptance evidence,
private configuration, or unrelated services.

Packaging uses the build-only backend `setuptools==82.0.1` under normal PEP 517/660
build isolation. The build backend is not a runtime dependency, and `wheel` is not
required by the exported package.

The optional pilot source is generated alongside the mandatory product but is
packaged only by `optional/processor-pilot/`; it remains outside base package
discovery, base scripts, mandatory worker tests, and the mandatory demonstration.

## Provenance and reproducibility

See `EXPORT_PROVENANCE.json` and `DEPENDENCY_BOUNDARY.md`. Every projected canonical
file records its upstream Git blob identity. Two candidates generated from the same
canonical commit and descriptor must have identical paths, modes, bytes, provenance,
and content-tree digest.

Generated candidates must be tested in disposable copies so installation, bytecode,
and test caches cannot mutate publication bytes.

## Contributions

Issues and discussion may happen here, but fixes are upstream-first. See
`CONTRIBUTING.md`.

## License

Publication license: **MIT**.

A generated candidate with an unset license or without canonical publication
authority must not be published.
