"""Milestone 12 handover tooling: the line-ending diagnosis of the fingerprint checks, the offline and online
model-provenance check (D-Q36), and the release manifest. Files, caches and Hub answers are SYNTHETIC, except
where a test reads this repository's committed records; no test makes a network request."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pytest

from eye_of_ra.adapters import model_provenance as mp
from eye_of_ra.adapters.evaluation_inputs import compare_inputs
from eye_of_ra.adapters.release_manifest import (
    compare_manifests,
    file_record,
    lock_packages,
    manifest_summary,
    workflow_commands,
)
from eye_of_ra.adapters.source_snapshot import LINE_ENDINGS_ONLY, compare, line_endings_only, take_snapshot
from eye_of_ra.config.settings import REPOSITORY_ROOT, Settings
from eye_of_ra.interfaces import cli_provenance, cli_release

REPO = "timm/synthetic-encoder"
REVISION = "a" * 40
CRLF, LF = bytes((13, 10)), bytes((10,))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- line endings ------------------------------------------------------------------------------------------


def test_a_file_that_differs_only_by_its_line_endings_is_named_as_such(tmp_path: Path) -> None:
    text = LF.join([b"alpha", b"beta", b""])
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_bytes(text)
    (tmp_path / "src" / "b.py").write_bytes(b"changed" + LF)
    recorded = {"file_sha256": {"src/a.py": _sha(text.replace(LF, CRLF)), "src/b.py": _sha(b"original" + LF)}}
    lines = compare(recorded, take_snapshot(tmp_path, ("src",)), tmp_path)
    assert lines == [f"{LINE_ENDINGS_ONLY} src/a.py", "changed: src/b.py"]
    assert compare(recorded, take_snapshot(tmp_path, ("src",))) == ["changed: src/a.py", "changed: src/b.py"]
    assert line_endings_only(tmp_path / "src" / "a.py", _sha(text))  # unchanged is trivially so
    assert not line_endings_only(tmp_path / "missing.py", _sha(text))


def test_the_input_check_names_line_endings_and_keeps_real_changes(tmp_path: Path) -> None:
    (tmp_path / "data.json").write_bytes(b"{}" + CRLF)
    entry = {"files": {"data.json": {"sha256": _sha(b"{}" + LF)}}}
    empty: dict[str, dict[str, object]] = {"groups": {}}
    recorded = {"repository_inputs": {"groups": {"g": entry}}, "build_artifacts": empty, "models": []}
    current = {
        "repository_inputs": {"groups": {"g": {"files": {"data.json": {"sha256": "0" * 64}}}}},
        "build_artifacts": empty,
        "models": [],
    }
    assert compare_inputs(recorded, current, tmp_path) == [f"{LINE_ENDINGS_ONLY} data.json"]
    assert compare_inputs(recorded, current) == ["changed: data.json"]


def test_the_checks_pass_on_line_endings_only_and_fail_on_anything_else(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    only = [f"{LINE_ENDINGS_ONLY} src/a.py"]
    assert cli_provenance._report_differences(only, tmp_path / "m.json", "source x") == cli_provenance.EXIT_OK
    assert "SAME CONTENT" in capsys.readouterr().out
    mixed = [*only, "changed: src/b.py"]
    assert cli_provenance._report_differences(mixed, tmp_path / "m.json", "source x") == 1
    out = capsys.readouterr().out
    assert "DIFFERENT: 1 difference(s)" in out and "line endings only" in out


# --- model provenance (D-Q36) ------------------------------------------------------------------------------


def _cache(root: Path, weights: bytes, main: str | None = REVISION) -> Path:
    folder = mp.cache_folder(root, REPO)
    (folder / "snapshots" / REVISION).mkdir(parents=True)
    (folder / "snapshots" / REVISION / "model.safetensors").write_bytes(weights)
    if main is not None:
        (folder / "refs").mkdir()
        (folder / "refs" / "main").write_text(main + "\n", encoding="utf-8")
    return folder


def test_the_cache_is_read_offline_and_the_upstream_stays_unverified(tmp_path: Path) -> None:
    weights = b"synthetic weights"
    _cache(tmp_path, weights)
    cache = mp.inspect_cache(tmp_path, REPO, REVISION, "model.safetensors")
    assert (cache.size, cache.sha256, cache.main_ref, cache.blob_etag) == (
        len(weights),
        _sha(weights),
        REVISION,
        None,
    )
    findings, verified = mp.assess(cache, _sha(weights), None)
    statuses = {finding.check: finding.status for finding in findings}
    assert not verified
    assert statuses["local SHA-256 against the recorded checksum"] == mp.MATCH
    assert statuses["blob ETag kept by the Hub client (LFS SHA-256 served at download)"] == mp.NOT_AVAILABLE
    assert statuses["upstream LFS SHA-256 and size at the pinned commit"] == mp.NOT_VERIFIED
    _findings, other = mp.assess(cache, "0" * 64, None)
    assert {f.status for f in _findings if f.check.startswith("local SHA-256")} == {mp.MISMATCH} and not other


def test_a_missing_file_another_main_and_a_branch_name_are_reported(tmp_path: Path) -> None:
    missing = mp.inspect_cache(tmp_path, REPO, REVISION, "model.safetensors")
    assert missing.snapshot_file is None and missing.sha256 is None
    findings, _ = mp.assess(missing, "0" * 64, None)
    assert findings[0].status == mp.MISSING and findings[1].status == mp.MISSING
    _cache(tmp_path, b"w", main="b" * 40)
    moved = mp.inspect_cache(tmp_path, REPO, REVISION, "model.safetensors")
    assert {f.check: f.status for f in mp.assess(moved, None, None)[0]}[
        "refs/main written by the Hub client at download"
    ] == mp.MISMATCH
    with pytest.raises(ValueError, match="40-character commit"):
        mp.inspect_cache(tmp_path, REPO, "main", "model.safetensors")


def test_a_blob_link_carries_the_etag_where_the_file_system_has_links(tmp_path: Path) -> None:
    weights = b"linked weights"
    folder = mp.cache_folder(tmp_path, REPO)
    (folder / "blobs").mkdir(parents=True)
    (folder / "blobs" / _sha(weights)).write_bytes(weights)
    (folder / "snapshots" / REVISION).mkdir(parents=True)
    try:
        (folder / "snapshots" / REVISION / "model.safetensors").symlink_to(folder / "blobs" / _sha(weights))
    except OSError:
        pytest.skip("this file system or account cannot create symbolic links")
    cache = mp.inspect_cache(tmp_path, REPO, REVISION, "model.safetensors")
    assert cache.blob_etag == _sha(weights)
    statuses = [finding.status for finding in mp.assess(cache, _sha(weights), None)[0]]
    assert statuses[3] == mp.MATCH


def test_upstream_evidence_verifies_only_when_hash_size_and_commit_agree(tmp_path: Path) -> None:
    weights = b"synthetic weights"
    _cache(tmp_path, weights)
    cache = mp.inspect_cache(tmp_path, REPO, REVISION, "model.safetensors")
    good = mp.UpstreamEvidence(REVISION, len(weights), _sha(weights))
    assert mp.assess(cache, _sha(weights), good)[1]
    for wrong in (
        mp.UpstreamEvidence(REVISION, len(weights), "f" * 64),
        mp.UpstreamEvidence(REVISION, len(weights) + 1, _sha(weights)),
        mp.UpstreamEvidence("b" * 40, len(weights), _sha(weights)),
        mp.UpstreamEvidence(REVISION, len(weights), None),
    ):
        findings, verified = mp.assess(cache, _sha(weights), wrong)
        assert not verified and findings[-1].status == mp.MISMATCH


@pytest.fixture
def provenance_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Settings, Path, bytes]:
    weights = b"synthetic weights"
    settings = Settings(_env_file=None, encoder_model="synthetic-encoder", encoder_revision=REVISION)
    _cache(tmp_path / "hub", weights)
    model = {"model_id": "timm:synthetic-encoder@224", "weights": {"sha256": _sha(weights)}}
    record = tmp_path / "inputs.json"
    record.write_text(json.dumps({"models": [model]}), encoding="utf-8")
    monkeypatch.setattr(cli_release, "EVALUATION_INPUTS", record)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    return settings, tmp_path / "hub", weights


def _never(*_args: str) -> mp.UpstreamEvidence:
    raise AssertionError("no network request may be made")


def test_the_command_is_offline_unless_asked_and_refuses_online_when_offline_is_set(
    provenance_world: tuple[Settings, Path, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings, hub, _weights = provenance_world
    offline = argparse.Namespace(online=False)
    assert cli_release.cmd_model_provenance(offline, settings, fetcher=_never, cache_root=hub) == 0
    assert "upstream NOT VERIFIED (D-Q36)" in capsys.readouterr().out
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    online = argparse.Namespace(online=True)
    assert cli_release.cmd_model_provenance(online, settings, fetcher=_never, cache_root=hub) == 2
    assert "HF_HUB_OFFLINE is set" in capsys.readouterr().err


def test_the_online_procedure_verifies_or_fails_on_the_hubs_record(
    provenance_world: tuple[Settings, Path, bytes], capsys: pytest.CaptureFixture[str]
) -> None:
    settings, hub, weights = provenance_world
    online = argparse.Namespace(online=True)
    asked: list[tuple[str, str, str]] = []

    def hub_record(repo: str, revision: str, filename: str) -> mp.UpstreamEvidence:
        asked.append((repo, revision, filename))
        return mp.UpstreamEvidence(revision, len(weights), _sha(weights))

    assert cli_release.cmd_model_provenance(online, settings, fetcher=hub_record, cache_root=hub) == 0
    assert asked == [("timm/synthetic-encoder", REVISION, "model.safetensors")]
    assert "upstream VERIFIED" in capsys.readouterr().out

    def other_file(repo: str, revision: str, filename: str) -> mp.UpstreamEvidence:
        return mp.UpstreamEvidence(revision, len(weights), "e" * 64)

    assert cli_release.cmd_model_provenance(online, settings, fetcher=other_file, cache_root=hub) == 1

    def unreachable(repo: str, revision: str, filename: str) -> mp.UpstreamEvidence:
        raise ConnectionError("secret7f3 host detail")

    assert cli_release.cmd_model_provenance(online, settings, fetcher=unreachable, cache_root=hub) == 1
    captured = capsys.readouterr()
    assert "ConnectionError" in captured.err and "secret7f3" not in captured.err + captured.out


# --- release manifest -----------------------------------------------------------------------------------


def test_the_helpers_read_the_lock_file_workflow_and_manifests(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(
        'requires-python = ">=3.12"\n[[package]]\nname = "torch"\nversion = "2.15.0"\n'
        '[[package]]\nname = "nvidia-cublas"\nversion = "1"\n[[package]]\nname = "triton"\nversion = "3"\n',
        encoding="utf-8",
    )
    packages = lock_packages(lock, ("torch", "absent"))
    assert packages["versions"] == {"torch": "2.15.0"} and packages["linux_gpu_packages"] == 2
    workflow = tmp_path / "ci.yml"
    workflow.write_text(
        "steps:\n  - name: a\n    run: uv run ruff check .\n  - run: uv run mypy\n", encoding="utf-8"
    )
    assert workflow_commands(workflow) == ["uv run ruff check .", "uv run mypy"]
    (tmp_path / "m").mkdir()
    rows = [{"split": "calib"}, {"split": "calib"}, {"split": "test"}, {}]
    (tmp_path / "m" / "manifest.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    sha = file_record(tmp_path, "m/manifest.jsonl")["sha256"]
    (tmp_path / "m" / "MANIFEST_SHA256").write_text(f"{sha}  manifest.jsonl\n", encoding="utf-8")
    summary = manifest_summary(tmp_path, "m/manifest.jsonl", "m/MANIFEST_SHA256")
    assert summary["sidecar_matches"] and summary["records_by_split"] == {"calib": 2, "none": 1, "test": 1}
    assert file_record(tmp_path, "absent.json") == {"path": "absent.json", "missing": True}


def test_repository_differences_fail_and_machine_differences_are_only_reported() -> None:
    recorded = {
        "recorded_at": "t1",
        "repository": {"base_commit": "a", "source_snapshot_sha256": "s"},
        "model": {"revision": "r"},
        "machine": {"python": "3.13.9"},
    }
    same = {
        **recorded,
        "recorded_at": "t2",
        "repository": {"base_commit": "b", "source_snapshot_sha256": "s"},
    }
    assert compare_manifests(recorded, {**same, "machine": {"python": "3.12.1"}}) == ([], ["machine.python"])
    changed = {**same, "model": {"revision": "q"}}
    assert compare_manifests(recorded, changed)[0] == ["model.revision"]


def test_the_manifest_of_this_repository_reads_its_committed_records(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(REPOSITORY_ROOT)
    settings = Settings(_env_file=None)
    manifest = cli_release.build_release_manifest(settings, Path())
    prereg = json.loads(Path("reports/milestone_09_preregistration.json").read_text(encoding="utf-8"))
    recognition = manifest["production_configuration"]["recognition"]
    assert recognition["threshold"] == prereg["production"]["recognition"]["threshold"]
    assert all(manifest["production_configuration"]["settings_defaults_match"].values())
    assert manifest["model"]["revision"] == settings.encoder_revision
    assert manifest["model"]["recorded_weights"]["sha256"].startswith("04d27f34")
    assert manifest["model"]["upstream_status"] == "NOT VERIFIED"
    assert all(dataset["sidecar_matches"] for dataset in manifest["datasets"])
    assert manifest["api"]["document_version"] == manifest["api"]["contract_version"]
    assert manifest["research_status"]["gate3_acceptance"]["statuses"]["AC-4"] == "not met"
    assert set(manifest["machine"]["images"].get("expected", {})) <= {"gallery", "calib", "val"}
    assert compare_manifests(manifest, cli_release.build_release_manifest(settings, Path()))[0] == []


def test_the_declared_statuses_are_those_the_status_document_states() -> None:
    status = (REPOSITORY_ROOT / "IMPLEMENTATION_STATUS.md").read_text(encoding="utf-8")
    for item, value, _source in cli_release.DECLARED_STATUS:
        assert f"{item}: {value}" in status, (item, value)


def test_the_command_writes_a_manifest_and_checks_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from eye_of_ra.interfaces.cli import main  # noqa: PLC0415

    monkeypatch.chdir(REPOSITORY_ROOT)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    out = tmp_path / "manifest.json"
    assert main(["release-manifest", "--out", str(out)]) == 0
    assert main(["release-manifest", "--check", str(out)]) == 0
    assert "RESULT: SAME" in capsys.readouterr().out
    recorded = json.loads(out.read_text(encoding="utf-8"))
    recorded["model"]["revision"] = "b" * 40
    recorded["machine"]["python"] = "0.0"
    out.write_text(json.dumps(recorded), encoding="utf-8")
    assert main(["release-manifest", "--check", str(out)]) == 1
    printed = capsys.readouterr().out
    assert (
        "DIFFERENT: model.revision" in printed
        and "machine-local difference (not a failure): machine.python" in printed
    )
    assert main(["release-manifest", "--check", str(tmp_path / "absent.json")]) == 2


def test_a_file_has_the_same_record_whatever_line_endings_the_working_tree_holds(tmp_path: Path) -> None:
    (tmp_path / "lf.json").write_bytes(LF.join([b"{", b'  "a": 1', b"}", b""]))
    (tmp_path / "crlf.json").write_bytes(CRLF.join([b"{", b'  "a": 1', b"}", b""]))
    lf, crlf = file_record(tmp_path, "lf.json"), file_record(tmp_path, "crlf.json")
    assert (lf["sha256"], lf["bytes"]) == (crlf["sha256"], crlf["bytes"])


def test_binary_files_and_stray_carriage_returns_are_never_line_endings_only(tmp_path: Path) -> None:
    """Review of Milestone 12: exchanging bytes 13 and 10 in an array is corruption, and a carriage return
    outside a CRLF pair changes the text."""
    vectors = bytes(range(256)) * 4 + LF * 8
    (tmp_path / "gallery_vectors.npy").write_bytes(vectors.replace(LF, CRLF))
    assert not line_endings_only(tmp_path / "gallery_vectors.npy", _sha(vectors))
    recorded = CRLF.join([b"a", b"b", b""])
    (tmp_path / "doubled.py").write_bytes(recorded.replace(CRLF, bytes((13,)) + CRLF))
    assert not line_endings_only(tmp_path / "doubled.py", _sha(recorded))
    (tmp_path / "nul.json").write_bytes(b"{}" + bytes((0,)) + CRLF)
    assert not line_endings_only(tmp_path / "nul.json", _sha(b"{}" + bytes((0,)) + LF))


def _strings(value: object) -> list[str]:
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return [value] if isinstance(value, str) else []


def test_the_manifest_is_the_same_on_every_operating_system_and_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(REPOSITORY_ROOT)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    plain = cli_release.build_release_manifest(Settings(_env_file=None), Path())
    repository = {key: value for key, value in plain.items() if key != "machine"}
    assert not [text for text in _strings(repository) if chr(92) in text], "a Windows path separator"
    monkeypatch.setenv("EYE_OF_RA_TEXT_RETRIEVER", "bm25")
    changed = cli_release.build_release_manifest(Settings(_env_file=None), Path())
    assert compare_manifests(plain, changed)[0] == []
    assert changed["machine"]["settings_differing_from_defaults"] == ["text_retriever"]
    assert set(plain["machine"]["images"]) >= {"expected", "present", "verified"}


def test_the_provenance_command_needs_the_repository_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(_env_file=None)
    assert cli_release.cmd_model_provenance(argparse.Namespace(online=False), settings, fetcher=_never) == 2
    assert "run from the repository root" in capsys.readouterr().err
