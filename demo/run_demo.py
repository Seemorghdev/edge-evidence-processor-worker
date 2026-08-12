"""Minimal standalone reference harness for the real exported processor-worker."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from apps.edge_agent import finalize
from apps.processor_worker import cli as processor_cli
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


def run_demo() -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="processor-worker-demo-") as temp:
        root = Path(temp)
        database = root / "authority.sqlite3"
        spool = root / "spool"
        spool.mkdir()
        media = root / "input.mp4"
        migrate(database)
        _generate_media(media)
        artifact_id = _seed(database, spool, media)

        first = processor_cli.main(
            ["run", "--database", str(database), "--spool-root", str(spool)]
        )
        if first != 0:
            raise SystemExit(f"first processor-worker run failed with exit {first}")
        second = processor_cli.main(
            ["run", "--database", str(database), "--spool-root", str(spool)]
        )
        if second != 0:
            raise SystemExit(f"idempotent processor-worker rerun failed with exit {second}")
        connection = sqlite3.connect(database)
        try:
            state, count = connection.execute(
                "SELECT min(state), count(*) FROM processing_jobs"
            ).fetchone()
        finally:
            connection.close()
        if state != "COMPLETE" or count != 1:
            raise SystemExit("demo did not produce exactly one COMPLETE deterministic job")
        return {"status": "pass", "input_artifact_id": artifact_id, "processing_jobs": count}


if __name__ == "__main__":
    print(json.dumps(run_demo(), sort_keys=True))
