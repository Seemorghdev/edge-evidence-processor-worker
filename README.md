# processor-worker

`processor-worker` is the bounded deterministic processing catch-up executable from
`Seemorghdev/edge-evidence-platform`.

This standalone repository is **generated**, not independently authored. Canonical
source changes are made in the monorepo and then re-exported from an exact Git
commit. The source commit for this generated tree is `a447a5aba94b239d9bb6682c930df16084f1d1af`.

## What is included

The export contains the already-developed worker and the minimum real canonical
processing dependency closure it needs. One invocation snapshots currently eligible
raw evidence and attempts only that deterministic snapshot. It does not create a
queue, scheduler state, daemon, source supervisor, replication service, or operator
API.

Existing SQLite/filesystem authority remains authoritative. A missing deterministic
processing job is backlog, `PREPARED` is resumable work, and `COMPLETE` is
verified/adopted work. The existing five-second exclusive spool-lock contention path
returns a deferred result so capture can retain authority and a later bounded run can
catch up.

## Run once

```text
processor-worker run --database PATH --spool-root PATH
```

`ffprobe` is a runtime prerequisite for processing real media. The reference demo
also uses `ffmpeg` to create a deterministic local test input.

Python runtime dependencies are intentionally empty (`dependencies = []`). Packaging
uses the build-only backend `setuptools==82.0.1` under normal PEP 517/660 build
isolation. The build backend is not a runtime dependency of `processor-worker`, and
`wheel` is not required by the exported package.

## Reference demo

After installing the package in an isolated environment:

```text
python demo/run_demo.py
```

The demo creates only temporary local SQLite/spool state, invokes the real exported
worker, proves one catch-up, and proves an exact rerun is idempotent. Demo bootstrap
code is reference material; it is not a second production implementation.

## Provenance and dependency boundary

See `EXPORT_PROVENANCE.json` and `DEPENDENCY_BOUNDARY.md`. Every projected canonical
file records its upstream Git blob identity. Recreating the export from the same
canonical commit and descriptor must produce the same content-tree digest.

## Contributions

Issues and discussion may happen here, but source fixes are upstream-first. See
`CONTRIBUTING.md`.

## License

Publication license: **MIT**.

A generated candidate with an unset license is not publication-authorized. The
canonical release gate must approve both license terms and publication before this
projection is pushed as a public repository.
