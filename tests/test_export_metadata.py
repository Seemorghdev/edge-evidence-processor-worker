"""Self-consistency checks for generated export provenance."""

from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROVENANCE = ROOT / "EXPORT_PROVENANCE.json"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tree_digest(files: dict[str, tuple[str, bytes]]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        mode, data = files[path]
        digest.update(path.encode())
        digest.update(b"\0")
        digest.update(mode.encode())
        digest.update(b"\0")
        digest.update(_sha(data).encode())
        digest.update(b"\n")
    return digest.hexdigest()


def test_provenance_covers_exact_generated_tree_and_hashes() -> None:
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    assert provenance["schema_version"] == 1
    assert len(provenance["canonical_commit"]) == 40
    modes = {}
    expected = {"EXPORT_PROVENANCE.json"}
    for item in provenance["projected_files"] + provenance["generated_files"]:
        path = item["output_path"]
        expected.add(path)
        modes[path] = item["mode"]
    actual = set()
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        parts = relative.parts
        if any(
            part in {".git", "__pycache__", ".pytest_cache", "build", "dist"}
            or part.endswith(".egg-info")
            for part in parts
        ):
            continue
        if path.suffix in {".pyc", ".pyo"}:
            continue
        actual.add(relative.as_posix())
    assert actual == expected

    for item in provenance["generated_files"]:
        data = (ROOT / item["output_path"]).read_bytes()
        assert _sha(data) == item["sha256"]

    files = {
        path: (modes.get(path, "100644"), (ROOT / path).read_bytes())
        for path in expected
        if path != "EXPORT_PROVENANCE.json"
    }
    assert _tree_digest(files) == provenance["content_tree_sha256"]


def test_processor_projection_identity_and_schema_closure_are_exact() -> None:
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    assert provenance["component"] == "processor-worker"
    assert provenance["canonical_repository"] == "Seemorghdev/edge-evidence-platform"
    assert provenance["entry_point"] == "apps.processor_worker.cli:main"
    assert provenance["public_license"] == "MIT"
    assert provenance["publication_authorized"] is True

    projected = {item["output_path"] for item in provenance["projected_files"]}
    assert "packages/database/migrations.py" in projected
    assert "packages/database/replication_target_migration_v10.py" in projected
    assert not any(
        path.startswith(("deploy/", "infra/", "acceptance/")) for path in projected
    )


def test_build_backend_is_exact_and_runtime_dependency_free() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["build-system"] == {
        "requires": ["setuptools==82.0.1"],
        "build-backend": "setuptools.build_meta",
    }
    assert project["project"]["dependencies"] == []
    assert all(not item.lower().startswith("wheel") for item in project["build-system"]["requires"])


def test_mit_publication_metadata_and_license_are_exact() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")

    assert project["project"]["license"] == {"text": "MIT"}
    assert provenance["public_license"] == "MIT"
    assert provenance["publication_authorized"] is True
    assert license_text.startswith("MIT License\n\nCopyright (c) 2026 Seemorgh\n")
    assert "Permission is hereby granted, free of charge" in license_text
    assert 'THE SOFTWARE IS PROVIDED "AS IS"' in license_text


def test_readme_freezes_product_role_and_demo_proof_class() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Project03 role" in readme
    assert "MISSING" in readme
    assert "PREPARED" in readme
    assert "COMPLETE" in readme
    assert "standalone_synthetic_processing" in readme
    assert "schema version 10" in readme
