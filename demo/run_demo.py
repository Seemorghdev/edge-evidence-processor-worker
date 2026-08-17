"""Standalone acceptance harness for the real exported processor worker."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from apps.edge_agent import finalize
from apps.processor_worker import cli as processor_cli
from apps.processor_worker import worker
from packages.database.migrations import migrate

_START = "2026-08-11T10:00:00Z"
_END = "2026-08-11T10:00:10Z"


def _require(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise SystemExit(f"required tool not found: {name}")
    return found


def _generate_media(path: Path) -> None:
    ffmpeg = _require("ffmpeg")
    _require("ffprobe")
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1280x720:rate=15",
            "-frames:v",
            "150",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-g",
            "15",
            "-keyint_min",
            "15",
            "-sc_threshold",
            "0",
            "-movflags",
            "+faststart",
            "-an",
            str(path),
        ],
        check=True,
    )


def _seed(database: Path, spool: Path, media: Path) -> str:
    media_bytes = media.read_bytes()
    digest = hashlib.sha256(media_bytes).hexdigest()
    artifact_id = f"sha256:{digest}"
    source_id = "demo-cam"
    final_media = spool / finalize.media_relative_path(digest)
    final_manifest = spool / finalize.manifest_relative_path(digest)
    final_media.parent.mkdir(parents=True, exist_ok=True)
    final_manifest.parent.mkdir(parents=True, exist_ok=True)
    final_media.write_bytes(media_bytes)
    manifest = {
        "schema_version": 1,
        "artifact_id": artifact_id,
        "source_id": source_id,
        "artifact_kind": "raw_media",
        "media_type": "video/mp4",
        "byte_size": len(media_bytes),
        "digest": {"algorithm": "sha256", "value": digest},
        "storage_uri": finalize.storage_uri(digest),
        "finalized_at": _END,
    }
    manifest_bytes = finalize.serialize_manifest(manifest)
    final_manifest.write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO artifacts (artifact_id, source_id, artifact_kind, media_type, "
            "byte_size, digest_algorithm, digest_value, storage_uri, manifest_uri, "
            "manifest_sha256, finalized_at) VALUES (?, ?, 'raw_media', 'video/mp4', ?, "
            "'sha256', ?, ?, ?, ?, ?)",
            (
                artifact_id,
                source_id,
                len(media_bytes),
                digest,
                finalize.storage_uri(digest),
                f"file:manifests/sha256/{digest[:2]}/{digest}.json",
                manifest_sha,
                _END,
            ),
        )
        connection.execute(
            "INSERT INTO expected_occurrences (occurrence_id, source_id, session_id, "
            "sequence_number, expected_started_at, expected_ended_at, state, artifact_id, "
            "terminal_at) VALUES ('occ-demo', ?, 'sess-demo', 1, ?, ?, 'COMPLETE', ?, ?)",
            (source_id, _START, _END, artifact_id, _END),
        )
        connection.execute(
            "INSERT INTO capture_occurrences (occurrence_id, source_id, session_id, "
            "sequence_number, capture_started_at, capture_ended_at, artifact_id) "
            "VALUES ('occ-demo', ?, 'sess-demo', 1, ?, ?, ?)",
            (source_id, _START, _END, artifact_id),
        )
        connection.execute(
            "INSERT INTO capture_occurrence_assertions (occurrence_id, source_id, "
            "artifact_id, manifest_layout, manifest_uri, manifest_sha256, finalized_at) "
            "VALUES ('occ-demo', ?, ?, 'legacy_digest_v1', ?, ?, ?)",
            (
                source_id,
                artifact_id,
                f"file:manifests/sha256/{digest[:2]}/{digest}.json",
                manifest_sha,
                _END,
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return artifact_id


def _snapshot(database: Path) -> dict[str, int]:
    candidates = worker.snapshot(database)
    return {
        "eligible": len(candidates),
        "missing": sum(item.prior_state == "MISSING" for item in candidates),
        "prepared": sum(item.prior_state == "PREPARED" for item in candidates),
        "complete": sum(item.prior_state == "COMPLETE" for item in candidates),
    }


def _invoke(database: Path, spool: Path) -> dict[str, object]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = processor_cli.main(
            ["run", "--database", str(database), "--spool-root", str(spool)]
        )
    if code != 0:
        raise SystemExit(f"processor-worker failed with exit {code}: {stderr.getvalue().strip()}")
    if stderr.getvalue().strip():
        raise SystemExit("processor-worker emitted unexpected stderr")
    lines = [line for line in stdout.getvalue().splitlines() if line.strip()]
    if len(lines) != 1:
        raise SystemExit("processor-worker did not emit exactly one JSON summary")
    payload = json.loads(lines[0])
    if not isinstance(payload, dict):
        raise SystemExit("processor-worker summary was not a JSON object")
    return payload


def _file_uri_path(spool: Path, uri: str) -> Path:
    if not uri.startswith("file:"):
        raise SystemExit("derived object URI was not a relative file URI")
    relative = Path(uri[5:])
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
        raise SystemExit("derived object URI was not canonical and relative")
    return spool.joinpath(*relative.parts)


def _verify_completion(
    database: Path,
    spool: Path,
    input_artifact_id: str,
) -> dict[str, object]:
    connection = sqlite3.connect(database)
    try:
        rows = connection.execute(
            "SELECT j.job_id, j.state, j.input_artifact_id, j.output_artifact_id, "
            "j.processor_name, j.processor_version, j.output_contract, "
            "l.parent_artifact_id, l.relation_type, a.artifact_kind, a.media_type, "
            "a.storage_uri, a.manifest_uri, a.digest_value, a.manifest_sha256 "
            "FROM processing_jobs j "
            "JOIN artifact_lineage l ON l.child_artifact_id = j.output_artifact_id "
            "JOIN artifacts a ON a.artifact_id = j.output_artifact_id"
        ).fetchall()
    finally:
        connection.close()
    if len(rows) != 1:
        raise SystemExit("demo did not produce exactly one processing job and lineage row")

    (
        job_id,
        state,
        recorded_input,
        output_artifact_id,
        processor_name,
        processor_version,
        output_contract,
        lineage_parent,
        relation_type,
        artifact_kind,
        media_type,
        storage_uri,
        manifest_uri,
        digest_value,
        manifest_sha256,
    ) = rows[0]

    report_path = _file_uri_path(spool, storage_uri)
    manifest_path = _file_uri_path(spool, manifest_uri)
    report_bytes = report_path.read_bytes()
    manifest_bytes = manifest_path.read_bytes()
    report = json.loads(report_bytes.decode("utf-8"))

    checks = {
        "job_complete": state == "COMPLETE",
        "input_bound": recorded_input == input_artifact_id,
        "output_identity_verified": (
            output_artifact_id == f"sha256:{digest_value}"
            and hashlib.sha256(report_bytes).hexdigest() == digest_value
        ),
        "manifest_sha256_verified": (
            hashlib.sha256(manifest_bytes).hexdigest() == manifest_sha256
        ),
        "lineage_verified": (
            lineage_parent == input_artifact_id and relation_type == "derived_from"
        ),
        "contract_verified": (
            processor_name == "artifact-fingerprint"
            and processor_version == "1"
            and output_contract == "artifact-fingerprint-report.v1"
            and artifact_kind == "metadata"
            and media_type
            == "application/vnd.seemorgh.artifact-fingerprint-report.v1+json"
            and report.get("report_kind") == "artifact-fingerprint-report.v1"
            and report.get("input", {}).get("artifact_id") == input_artifact_id
        ),
    }
    if not all(checks.values()):
        raise SystemExit(f"derived output verification failed: {checks}")

    return {
        "job_id": job_id,
        "output_artifact_id": output_artifact_id,
        **checks,
    }


def _expect_summary(
    summary: dict[str, object],
    *,
    already_complete: int,
    newly_completed: int,
) -> None:
    expected = {
        "status": "pass",
        "snapshot_eligible": 1,
        "already_complete": already_complete,
        "prepared_resumed": 0,
        "newly_completed": newly_completed,
        "deferred": 0,
        "remaining": 0,
    }
    if summary != expected:
        raise SystemExit(f"unexpected processor-worker summary: {summary}")


def run_demo() -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="processor-worker-demo-") as temp:
        root = Path(temp)
        database = root / "authority.sqlite3"
        spool = root / "spool"
        spool.mkdir()
        media = root / "input.mp4"
        migration = migrate(database)
        if migration.current_version != 10:
            raise SystemExit("processor export did not create a schema-v10 authority database")
        _generate_media(media)
        artifact_id = _seed(database, spool, media)

        initial = _snapshot(database)
        if initial != {"eligible": 1, "missing": 1, "prepared": 0, "complete": 0}:
            raise SystemExit(f"unexpected initial processor backlog: {initial}")

        first = _invoke(database, spool)
        _expect_summary(first, already_complete=0, newly_completed=1)
        verification = _verify_completion(database, spool, artifact_id)

        second = _invoke(database, spool)
        _expect_summary(second, already_complete=1, newly_completed=0)

        return {
            "schema_version": 1,
            "proof_class": "standalone_synthetic_processing",
            "status": "pass",
            "authority": {
                "database_schema_version": migration.current_version,
                "input_artifact_id": artifact_id,
            },
            "initial_backlog": initial,
            "first_run": first,
            "verification": verification,
            "second_run": second,
            "invariants": {
                "bounded_snapshot": True,
                "derived_output_and_lineage_verified": True,
                "exact_rerun_is_noop": True,
                "remaining_work_is_zero": True,
                "temporary_local_state_only": True,
            },
        }


if __name__ == "__main__":
    print(json.dumps(run_demo(), sort_keys=True, separators=(",", ":")))
