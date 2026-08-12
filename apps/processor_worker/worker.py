"""SPEC-020 bounded catch-up worker over existing SPEC-007 processing authority.

The worker owns no new queue or state machine. One invocation takes a read-only
snapshot of currently eligible raw artifacts, then reuses the exact SPEC-007
``process_artifact`` orchestration for that frozen snapshot in deterministic order.

Eligibility is existing authority only:
- raw_media/video/mp4 artifact;
- exactly one COMPLETE capture assertion;
- the deterministic ``integrity`` processing identity.

A missing deterministic processing job is backlog, PREPARED is resumable work, and
COMPLETE is verified/adopted work. The exact five-second spool-lock busy condition
is an expected deferred outcome: capture keeps its shared lock and a later worker
invocation can catch up. Every other failure is path-neutral and fail-closed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from apps.edge_agent import migration_history
from apps.edge_agent import process as process_mod
from apps.edge_agent.finalize import FinalizeError
from packages.processing import fingerprint

_PROFILE = "integrity"
_SQLITE_TIMEOUT_SECONDS = 5.0
_LOCK_BUSY_MESSAGE = "could not acquire spool lock within 5 s (another operation holds it)"


class ProcessorWorkerError(Exception):
    """Path-neutral worker failure carrying one stable finding and exit code."""

    def __init__(self, finding: str, code: int) -> None:
        super().__init__(finding)
        self.finding = finding
        self.code = code


@dataclass(frozen=True)
class Candidate:
    artifact_id: str
    digest_hex: str
    prior_state: str  # MISSING | PREPARED | COMPLETE


@dataclass(frozen=True)
class RunSummary:
    snapshot_eligible: int
    already_complete: int
    prepared_resumed: int
    newly_completed: int
    deferred: int
    remaining: int
    status: str

    def public(self) -> dict[str, int | str]:
        return {
            "status": self.status,
            "snapshot_eligible": self.snapshot_eligible,
            "already_complete": self.already_complete,
            "prepared_resumed": self.prepared_resumed,
            "newly_completed": self.newly_completed,
            "deferred": self.deferred,
            "remaining": self.remaining,
        }


def _connect_readonly(database: Path) -> sqlite3.Connection:
    if not database.is_file():
        raise ProcessorWorkerError("database_unavailable", code=7)
    try:
        connection = sqlite3.connect(
            database.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=_SQLITE_TIMEOUT_SECONDS,
        )
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {int(_SQLITE_TIMEOUT_SECONDS * 1000)}")
        return connection
    except (OSError, sqlite3.Error) as exc:
        raise ProcessorWorkerError("database_unavailable", code=7) from exc


def _require_authority(connection: sqlite3.Connection) -> None:
    try:
        if not migration_history.accepts_from(connection, 8):
            raise ProcessorWorkerError("database_migration_required", code=7)
        required = {"artifacts", "capture_occurrence_assertions", "processing_jobs"}
        present = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if not required.issubset(present):
            raise ProcessorWorkerError("database_migration_required", code=7)
    except ProcessorWorkerError:
        raise
    except sqlite3.Error as exc:
        raise ProcessorWorkerError("database_integrity_failure", code=7) from exc


def _expected_identity(artifact_id: str) -> tuple[str, str, str, str, str, str]:
    return (
        artifact_id,
        fingerprint.PROCESSOR_NAME,
        fingerprint.PROCESSOR_VERSION,
        fingerprint.OUTPUT_CONTRACT,
        fingerprint.canonical_parameters(_PROFILE).decode("utf-8"),
        fingerprint.parameters_sha256(_PROFILE),
    )


def _job_state(
    connection: sqlite3.Connection,
    *,
    artifact_id: str,
    digest_hex: str,
) -> str:
    expected_job_id = fingerprint.job_id_for(digest_hex, _PROFILE)
    expected = _expected_identity(artifact_id)

    row = connection.execute(
        "SELECT input_artifact_id, processor_name, processor_version, output_contract, "
        "parameters_json, parameters_sha256, state FROM processing_jobs WHERE job_id = ?",
        (expected_job_id,),
    ).fetchone()
    if row is not None:
        if tuple(row[:6]) != expected:
            raise ProcessorWorkerError("processing_job_identity_conflict", code=4)
        state = str(row[6])
        if state not in ("PREPARED", "COMPLETE"):
            raise ProcessorWorkerError("processing_job_state_invalid", code=6)
        return state

    # Detect an impossible/corrupt identity row whose UNIQUE tuple is correct but
    # whose deterministic UUIDv5 job_id is not. Do not let process_artifact reach a
    # less-specific SQLite uniqueness error before the worker can classify it.
    identity_row = connection.execute(
        "SELECT job_id, parameters_json, state FROM processing_jobs "
        "WHERE input_artifact_id = ? AND processor_name = ? AND processor_version = ? "
        "AND output_contract = ? AND parameters_sha256 = ?",
        (
            artifact_id,
            fingerprint.PROCESSOR_NAME,
            fingerprint.PROCESSOR_VERSION,
            fingerprint.OUTPUT_CONTRACT,
            fingerprint.parameters_sha256(_PROFILE),
        ),
    ).fetchone()
    if identity_row is not None:
        if (
            str(identity_row[0]) != expected_job_id
            or str(identity_row[1]) != expected[4]
        ):
            raise ProcessorWorkerError("processing_job_identity_conflict", code=4)
        state = str(identity_row[2])
        if state not in ("PREPARED", "COMPLETE"):
            raise ProcessorWorkerError("processing_job_state_invalid", code=6)
        return state
    return "MISSING"


def snapshot(database: Path) -> tuple[Candidate, ...]:
    """Take one deterministic read-only snapshot of currently eligible work."""
    connection = _connect_readonly(database)
    try:
        _require_authority(connection)
        try:
            rows = connection.execute(
                "SELECT a.artifact_id, a.digest_value "
                "FROM artifacts AS a "
                "JOIN capture_occurrence_assertions AS ca "
                "  ON ca.artifact_id = a.artifact_id "
                "WHERE a.artifact_kind = 'raw_media' AND a.media_type = 'video/mp4' "
                "GROUP BY a.artifact_id, a.digest_value "
                "HAVING COUNT(*) = 1 "
                "ORDER BY a.artifact_id"
            ).fetchall()
            candidates = []
            for artifact_id, digest_hex in rows:
                state = _job_state(
                    connection,
                    artifact_id=str(artifact_id),
                    digest_hex=str(digest_hex),
                )
                candidates.append(
                    Candidate(
                        artifact_id=str(artifact_id),
                        digest_hex=str(digest_hex),
                        prior_state=state,
                    )
                )
            return tuple(candidates)
        except ProcessorWorkerError:
            raise
        except (sqlite3.Error, ValueError) as exc:
            raise ProcessorWorkerError("database_integrity_failure", code=7) from exc
    finally:
        connection.close()


def _finding_for_processing_error(code: int) -> str:
    return {
        2: "processing_invalid_argument",
        3: "processing_prerequisite_missing",
        4: "processing_identity_conflict",
        5: "processing_filesystem_failure",
        6: "processing_evidence_failure",
        7: "processing_database_failure",
    }.get(code, "processing_failure")


def _process_candidate(database: Path, spool_root: Path, candidate: Candidate) -> str:
    request = process_mod.ProcessRequest(
        database_path=str(database),
        spool_root=str(spool_root),
        input_artifact_id=candidate.artifact_id,
        profile=_PROFILE,
    )
    try:
        disposition, _plan = process_mod.process_artifact(request)
    except FinalizeError as exc:
        if exc.code == 7 and str(exc) == _LOCK_BUSY_MESSAGE:
            return "deferred"
        raise ProcessorWorkerError(_finding_for_processing_error(exc.code), exc.code) from exc
    except ProcessorWorkerError:
        raise
    except Exception as exc:
        # Never leak an unexpected exception's potentially path-bearing text through
        # the public worker surface. The chained exception remains available to local
        # debugging/reviewer execution without becoming CLI output.
        raise ProcessorWorkerError("processing_internal_failure", code=7) from exc
    if disposition not in ("created", "existing"):
        raise ProcessorWorkerError("processing_disposition_invalid", code=6)
    return disposition


def run(database: Path, spool_root: Path) -> RunSummary:
    """Process one frozen eligibility snapshot, sequentially and fail-closed."""
    if not spool_root.is_dir():
        raise ProcessorWorkerError("spool_unavailable", code=5)

    candidates = snapshot(database)
    already_complete = 0
    prepared_resumed = 0
    newly_completed = 0
    deferred = 0

    for candidate in candidates:
        outcome = _process_candidate(database, spool_root, candidate)
        if outcome == "deferred":
            deferred = 1
            break
        if candidate.prior_state == "COMPLETE":
            already_complete += 1
        elif candidate.prior_state == "PREPARED":
            prepared_resumed += 1
        elif candidate.prior_state == "MISSING":
            newly_completed += 1
        else:  # defensive; snapshot() freezes the only valid states.
            raise ProcessorWorkerError("processing_job_state_invalid", code=6)

    completed = already_complete + prepared_resumed + newly_completed
    remaining = len(candidates) - completed
    status = "pass" if remaining == 0 else "deferred"
    return RunSummary(
        snapshot_eligible=len(candidates),
        already_complete=already_complete,
        prepared_resumed=prepared_resumed,
        newly_completed=newly_completed,
        deferred=deferred,
        remaining=remaining,
        status=status,
    )
