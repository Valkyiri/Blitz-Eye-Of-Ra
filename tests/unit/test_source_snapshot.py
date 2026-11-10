"""Run provenance: the base commit and the fingerprint of the source that actually ran. Files and
repositories are SYNTHETIC and created in a temporary directory, except for one check on this repository."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from eye_of_ra.adapters.source_snapshot import (
    SNAPSHOT_PATHS,
    combine_hashes,
    compare,
    fingerprint,
    run_provenance,
    snapshot_files,
    take_snapshot,
)
from eye_of_ra.interfaces.cli import main

GIT = shutil.which("git")
needs_git = pytest.mark.skipif(GIT is None, reason="git is not installed")


def _tree(root: Path) -> None:
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src" / "pkg" / "a.py").write_text("A = 1\n", encoding="utf-8", newline="\n")
    (root / "tests" / "test_a.py").write_text("def test_a():\n    pass\n", encoding="utf-8", newline="\n")
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8", newline="\n")


def _git(root: Path, *arguments: str) -> str:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "core.autocrlf=false"]
    result = subprocess.run(
        ["git", "-C", str(root), *identity, *arguments], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def test_the_fingerprint_depends_on_every_file_and_on_nothing_else(tmp_path: Path) -> None:
    _tree(tmp_path)
    files = ["tests/test_a.py", "src/pkg/a.py", "pyproject.toml"]
    digest, entries = fingerprint(tmp_path, files)
    assert len(digest) == 64 and [name for name, _hash in entries] == sorted(files)
    assert fingerprint(tmp_path, list(reversed(files)))[0] == digest  # order of listing does not matter
    assert fingerprint(tmp_path, [*files, "src/pkg/a.py"])[0] == digest  # nor does a repeated name
    (tmp_path / "src" / "pkg" / "a.py").write_text("A = 2\n", encoding="utf-8", newline="\n")
    assert fingerprint(tmp_path, files)[0] != digest  # one changed byte changes it
    (tmp_path / "src" / "pkg" / "a.py").write_text("A = 1\n", encoding="utf-8", newline="\n")
    assert fingerprint(tmp_path, files)[0] == digest
    (tmp_path / "src" / "pkg" / "b.py").write_text("B = 1\n", encoding="utf-8", newline="\n")
    assert fingerprint(tmp_path, [*files, "src/pkg/b.py"])[0] != digest  # so does one more file


def test_without_git_the_tree_is_walked_and_caches_are_left_out(tmp_path: Path) -> None:
    _tree(tmp_path)
    cache = tmp_path / "src" / "pkg" / "__pycache__"
    cache.mkdir()
    (cache / "a.cpython-313.pyc").write_bytes(b"\x00")
    (tmp_path / "src" / "pkg" / "stale.pyc").write_bytes(b"\x00")
    files, listing = snapshot_files(tmp_path, ("src", "tests", "pyproject.toml", "uv.lock"))
    assert files == ["pyproject.toml", "src/pkg/a.py", "tests/test_a.py"] and "walk" in listing
    snapshot = take_snapshot(tmp_path)
    assert snapshot.summary()["files"] == 3 and "file_sha256" not in snapshot.summary()
    assert set(snapshot.manifest()["file_sha256"]) == set(files)
    provenance = run_provenance(tmp_path)
    assert provenance["base_commit"] is None and provenance["source_matches_base_commit"] is None
    assert provenance["source_snapshot"]["sha256"] == snapshot.sha256


@needs_git
def test_untracked_files_are_in_the_snapshot_and_ignored_ones_are_not(tmp_path: Path) -> None:
    _tree(tmp_path)
    (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8", newline="\n")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")
    clean = run_provenance(tmp_path)
    assert clean["base_commit"] == base and clean["source_matches_base_commit"] is True
    assert "identifies the code that ran" in clean["note"]

    # an uncommitted milestone: a new, untracked source file, a changed tracked one and an ignored log
    (tmp_path / "src" / "pkg" / "new_module.py").write_text("NEW = 1\n", encoding="utf-8", newline="\n")
    (tmp_path / "tests" / "test_a.py").write_text(
        "def test_a():\n    assert 1\n", encoding="utf-8", newline="\n"
    )
    (tmp_path / "src" / "pkg" / "debug.log").write_text("noise\n", encoding="utf-8", newline="\n")
    files, listing = snapshot_files(tmp_path)
    assert "src/pkg/new_module.py" in files and "src/pkg/debug.log" not in files and "git ls-files" in listing
    dirty = run_provenance(tmp_path)
    assert dirty["base_commit"] == base  # still the same commit, which no longer holds the code
    assert (
        dirty["source_matches_base_commit"] is False and "does NOT contain the code that ran" in dirty["note"]
    )
    assert dirty["source_snapshot"]["sha256"] != clean["source_snapshot"]["sha256"]
    assert dirty["source_snapshot"]["files"] == clean["source_snapshot"]["files"] + 1

    # once the same files are committed, the commit identifies them and the fingerprint is unchanged
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "milestone")
    committed = run_provenance(tmp_path)
    assert committed["source_matches_base_commit"] is True and committed["base_commit"] != base
    assert committed["source_snapshot"]["sha256"] == dirty["source_snapshot"]["sha256"]


def test_a_recorded_manifest_is_compared_file_by_file(tmp_path: Path) -> None:
    _tree(tmp_path)
    recorded = take_snapshot(tmp_path).manifest()
    assert compare(recorded, take_snapshot(tmp_path)) == []
    (tmp_path / "src" / "pkg" / "a.py").write_text("A = 3\n", encoding="utf-8", newline="\n")
    (tmp_path / "src" / "pkg" / "c.py").write_text("C = 1\n", encoding="utf-8", newline="\n")
    (tmp_path / "tests" / "test_a.py").unlink()
    assert compare(recorded, take_snapshot(tmp_path)) == [
        "changed: src/pkg/a.py",
        "missing now: tests/test_a.py",
        "new now: src/pkg/c.py",
    ]
    forged = {**recorded, "sha256": "0" * 64}
    (tmp_path / "src" / "pkg" / "a.py").write_text("A = 1\n", encoding="utf-8", newline="\n")
    (tmp_path / "src" / "pkg" / "c.py").unlink()
    (tmp_path / "tests" / "test_a.py").write_text("def test_a():\n    pass\n", encoding="utf-8", newline="\n")
    assert compare(forged, take_snapshot(tmp_path)) == [
        "the recorded fingerprint does not match its own file list"
    ]


@pytest.mark.integration
def test_the_command_records_and_checks_this_repository(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = tmp_path / "snapshot.json"
    assert main(["source-snapshot", "--out", str(manifest)]) == 0
    recorded = json.loads(manifest.read_text(encoding="utf-8"))
    assert recorded["paths"] == list(SNAPSHOT_PATHS) and recorded["files"] == len(recorded["file_sha256"])
    assert "tests/unit/test_source_snapshot.py" in recorded["file_sha256"]
    assert {"base_commit", "source_matches_base_commit", "note", "method", "sha256"} <= set(recorded)
    assert main(["source-snapshot", "--check", str(manifest)]) == 0
    assert "SAME" in capsys.readouterr().out
    first = next(iter(recorded["file_sha256"]))
    recorded["file_sha256"][first] = "0" * 64
    manifest.write_text(json.dumps(recorded), encoding="utf-8")
    assert main(["source-snapshot", "--check", str(manifest)]) == 1
    assert f"changed: {first}" in capsys.readouterr().out
    assert main(["source-snapshot", "--check", str(tmp_path / "absent.json")]) == 2


@pytest.mark.integration
def test_recorded_snapshot_manifests_are_consistent_with_the_method() -> None:
    """Every source snapshot recorded under ``reports/`` carries a fingerprint that is exactly the method
    applied to its own file list, so a later change of the method cannot go unnoticed."""
    reports = Path(__file__).resolve().parents[2] / "reports"
    manifests = sorted(reports.glob("*source_snapshot*.json"))
    for manifest in manifests:
        recorded = json.loads(manifest.read_text(encoding="utf-8"))
        assert combine_hashes(list(recorded["file_sha256"].items())) == recorded["sha256"], manifest.name
        assert recorded["files"] == len(recorded["file_sha256"])
    assert combine_hashes([("b", "2"), ("a", "1")]) == combine_hashes([("a", "1"), ("b", "2")])
