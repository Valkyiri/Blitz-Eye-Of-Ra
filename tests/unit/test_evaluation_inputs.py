"""Evaluation-input fingerprinting: the data an evaluation reads, kept apart from the source fingerprint.
Every file, repository and report here is SYNTHETIC and lives in a temporary directory, except for one check
on the repository's own inputs."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.embeddings_io import embedding_stem
from eye_of_ra.adapters.evaluation_inputs import (
    ARTIFACTS,
    IGNORED,
    REPOSITORY,
    TRACKED_CHANGED,
    TRACKED_UNCHANGED,
    UNKNOWN,
    UNTRACKED,
    InputGroup,
    compare_inputs,
    file_hashes,
    file_sha256,
    fingerprint_inputs,
    git_state,
    summary,
)
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.adapters.source_snapshot import take_snapshot
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.slice import SliceSpec
from eye_of_ra.interfaces.cli import main
from eye_of_ra.interfaces.cli_provenance import (
    VOLATILE_REPORT_FIELDS,
    collect_evaluation_inputs,
    differences_between_reports,
    evaluation_provenance,
    relation_to_evaluation,
)

ENCODER = "timm:synthetic_encoder@224"
WEIGHTS = {"repo_id": "synthetic/encoder", "filename": "model.safetensors", "sha256": "ab" * 32}
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _groups(root: Path) -> list[InputGroup]:
    manifest = _write(root / "data" / "manifest.jsonl", '{"image_id": "img_1"}\n')
    sidecar = _write(root / "data" / "MANIFEST_SHA256", f"{file_sha256(manifest)}  manifest.jsonl\n")
    registry = _write(root / "data" / "landmarks.json", '{"landmarks": []}\n')
    index = _write(root / "artifacts" / "gallery_meta.json", '{"count": 1}\n')
    return [
        InputGroup("registry", "registry", REPOSITORY, (registry,)),
        InputGroup(
            "manifests", "manifest and sidecar", REPOSITORY, (manifest, sidecar), ((manifest, sidecar),)
        ),
        InputGroup("gallery", "gallery index", ARTIFACTS, (index,)),
    ]


def test_inputs_are_fingerprinted_per_group_and_per_layer(tmp_path: Path) -> None:
    groups = _groups(tmp_path)
    models = [{"component": "image encoder", "model_id": ENCODER, "weights": WEIGHTS, "hashed_here": False}]
    manifest = fingerprint_inputs(tmp_path, groups, models)
    assert manifest["complete"] and manifest["missing"] == [] and manifest["files"] == 4
    assert manifest[REPOSITORY]["files"] == 3 and manifest[ARTIFACTS]["files"] == 1
    assert set(manifest[REPOSITORY]["groups"]) == {"registry", "manifests"}
    entry = manifest[REPOSITORY]["groups"]["registry"]["files"]["data/landmarks.json"]
    assert entry["sha256"] == file_sha256(tmp_path / "data" / "landmarks.json") and entry["bytes"] > 0
    # three different fingerprints: the two layers and the whole
    assert len({manifest["sha256"], manifest[REPOSITORY]["sha256"], manifest[ARTIFACTS]["sha256"]}) == 3
    assert "NOT the source-code fingerprint" in manifest["kind"]
    assert "cannot be rebuilt from the repository alone" in manifest[ARTIFACTS]["note"]
    # the sidecar is checked against the file it stands beside
    assert manifest["checks_ok"] and "checksum sidecar" in manifest["checks"][0]["check"]
    # a model is identified, never hashed
    assert manifest["models"] == models and "model.safetensors" not in file_hashes(manifest)

    # a changed repository input changes its group, its layer and the whole; the artifact layer is untouched
    _write(tmp_path / "data" / "landmarks.json", '{"landmarks": ["lm_x"]}\n')
    changed = fingerprint_inputs(tmp_path, groups, models)
    assert (
        changed[REPOSITORY]["groups"]["registry"]["sha256"]
        != manifest[REPOSITORY]["groups"]["registry"]["sha256"]
    )
    assert (
        changed[REPOSITORY]["sha256"] != manifest[REPOSITORY]["sha256"]
        and changed["sha256"] != manifest["sha256"]
    )
    assert changed[ARTIFACTS]["sha256"] == manifest[ARTIFACTS]["sha256"]
    assert (
        changed[REPOSITORY]["groups"]["manifests"]["sha256"]
        == manifest[REPOSITORY]["groups"]["manifests"]["sha256"]
    )
    assert compare_inputs(manifest, changed) == ["changed: data/landmarks.json"]
    assert compare_inputs(manifest, manifest) == []
    other_models = [{**models[0], "weights": {**WEIGHTS, "sha256": "cd" * 32}}]
    assert compare_inputs(manifest, fingerprint_inputs(tmp_path, _groups(tmp_path), other_models)) == [
        "changed: model identifiers"
    ]


def test_missing_inputs_and_wrong_sidecars_are_reported_not_hidden(tmp_path: Path) -> None:
    groups = _groups(tmp_path)
    (tmp_path / "artifacts" / "gallery_meta.json").unlink()
    _write(tmp_path / "data" / "MANIFEST_SHA256", f"{'0' * 64}  manifest.jsonl\n")
    manifest = fingerprint_inputs(tmp_path, groups, checks=[{"check": "given", "ok": True}])
    assert not manifest["complete"] and manifest["missing"] == ["artifacts/gallery_meta.json"]
    assert manifest[ARTIFACTS]["sha256"] is None and manifest[ARTIFACTS]["files"] == 0
    assert not manifest["checks_ok"] and [check["ok"] for check in manifest["checks"]] == [True, False]
    brief = summary(manifest)
    assert brief["complete"] is False and brief["checks_ok"] is False
    assert "files" in brief[REPOSITORY] and isinstance(brief[REPOSITORY]["groups"]["registry"], str)
    assert "checks" not in brief  # the per-file lists and check details stay in the manifest


def test_the_source_fingerprint_and_the_input_fingerprint_are_independent(tmp_path: Path) -> None:
    _write(tmp_path / "src" / "pkg" / "a.py", "A = 1\n")
    groups = _groups(tmp_path)
    source, inputs = take_snapshot(tmp_path).sha256, fingerprint_inputs(tmp_path, groups)["sha256"]
    assert source != inputs
    _write(tmp_path / "src" / "pkg" / "a.py", "A = 2\n")  # the code changes, the data does not
    assert take_snapshot(tmp_path).sha256 != source
    assert fingerprint_inputs(tmp_path, groups)["sha256"] == inputs
    source = take_snapshot(tmp_path).sha256
    _write(
        tmp_path / "data" / "landmarks.json", '{"landmarks": ["lm_y"]}\n'
    )  # the data changes, the code not
    assert take_snapshot(tmp_path).sha256 == source
    assert fingerprint_inputs(tmp_path, groups)["sha256"] != inputs


@needs_git
def test_every_input_is_labelled_with_how_it_stands_to_the_base_commit(tmp_path: Path) -> None:
    def git(*arguments: str) -> None:
        identity = [
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "core.autocrlf=false",
        ]
        subprocess.run(["git", "-C", str(tmp_path), *identity, *arguments], capture_output=True, check=True)

    assert git_state(tmp_path, "data/landmarks.json") == UNKNOWN  # not a repository yet
    _write(tmp_path / ".gitignore", "artifacts/\n")
    _write(tmp_path / "data" / "landmarks.json", "{}\n")
    _write(tmp_path / "data" / "sources.json", "{}\n")
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    _write(tmp_path / "data" / "sources.json", '{"changed": true}\n')
    _write(tmp_path / "data" / "answers.json", "{}\n")
    _write(tmp_path / "artifacts" / "calibration.json", "{}\n")
    assert git_state(tmp_path, "data/landmarks.json") == TRACKED_UNCHANGED
    assert git_state(tmp_path, "data/sources.json") == TRACKED_CHANGED
    assert git_state(tmp_path, "data/answers.json") == UNTRACKED
    assert git_state(tmp_path, "artifacts/calibration.json") == IGNORED


def test_two_reports_are_compared_apart_from_time_timing_and_provenance() -> None:
    first = {
        "generated_at": "2026-01-01T00:00:00Z",
        "git_commit": "abc",
        "latency_ms": {"p50": 1},
        "questions": {"variants": {"grounded": {"correct": 85, "cases": {"a": True}}}},
        "answer_set": {"sha256": "x"},
    }
    second = {
        **first,
        "generated_at": "2026-02-02T00:00:00Z",
        "provenance": {"base_commit": "abc"},
        "latency_ms": {"p50": 9},
        "evaluation_seconds": 3.0,
    }
    assert differences_between_reports(first, second) == []
    assert {"generated_at", "provenance", "latency_ms"} <= set(VOLATILE_REPORT_FIELDS)
    second["questions"] = {"variants": {"grounded": {"correct": 84, "cases": {"a": False}}}}
    second["answer_set"] = {"sha256": "y"}
    assert differences_between_reports(first, second) == [
        "/answer_set/sha256",
        "/questions/variants/grounded/cases/a",
        "/questions/variants/grounded/correct",
    ]


# --- the inputs of an answer evaluation ---------------------------------------------------------------------


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Settings, SliceSpec, Path]:
    """A synthetic repository with every kind of input, entered as the working directory."""
    spec = load_slice_spec(REPOSITORY_ROOT / "data" / "slice" / "slice-0.2.0.json")
    data, artifacts = tmp_path / "data", tmp_path / "artifacts" / spec.slice_id
    _write(data / "landmarks.json", "{}\n")
    _write(data / "slice" / "slice-0.1.0.json", '{"v": 1}\n')
    _write(data / "slice" / "slice-0.2.0.json", '{"v": 2}\n')
    for version in ("slice-0.1.0", spec.slice_id):
        manifest = _write(data / "manifests" / version / "manifest.jsonl", f'{{"slice": "{version}"}}\n')
        _write(manifest.with_name("MANIFEST_SHA256"), f"{file_sha256(manifest)}  manifest.jsonl\n")
    for name in ("chunks.jsonl", "corpus.json", "aliases.json"):
        _write(data / "corpus" / spec.slice_id / name, f'{{"file": "{name}"}}\n')
    _write(data / "corpus" / "sources.json", "{}\n")
    _write(data / "corpus" / "eval" / "questions-0.1.0.json", '{"questions": []}\n')
    cases = _write(data / "corpus" / "eval" / "answers-0.1.0.json", '{"cases": []}\n')
    active = file_sha256(data / "manifests" / spec.slice_id / "manifest.jsonl")
    calibration = {
        "encoder": ENCODER,
        "calibrated_at": "2026-11-09T17:36:58",
        "dataset": {"manifest_sha256": active},
    }
    _write(artifacts / "calibration.json", json.dumps(calibration))
    _write(
        artifacts / "gallery" / "gallery_build.json", json.dumps({"model_id": ENCODER, "weights": WEIGHTS})
    )
    _write(artifacts / "gallery" / "gallery_meta.json", "{}\n")
    _write(artifacts / "gallery" / "gallery_vectors.npy", "vectors\n")
    stem = embedding_stem(ENCODER)
    _write(artifacts / "embeddings" / f"{stem}.npy", "vectors\n")
    _write(artifacts / "embeddings" / f"{stem}.json", "{}\n")
    _write(
        artifacts / "embeddings" / f"{stem}.asset.json", json.dumps({"model_id": ENCODER, "weights": WEIGHTS})
    )
    settings = Settings(
        _env_file=None,
        registry_path=data / "landmarks.json",
        slice_spec_path=data / "slice" / "slice-0.2.0.json",
        manifests_dir=data / "manifests",
        corpus_dir=data / "corpus",
        corpus_sources_path=data / "corpus" / "sources.json",
        artifacts_dir=tmp_path / "artifacts",
    )
    monkeypatch.chdir(tmp_path)
    return settings, spec, cases


def test_an_answer_evaluation_lists_every_kind_of_input(world: tuple[Settings, SliceSpec, Path]) -> None:
    settings, spec, cases = world
    manifest = collect_evaluation_inputs(settings, spec, cases)
    assert manifest["complete"] and manifest["checks_ok"], manifest["missing"]
    repository, artifacts = manifest[REPOSITORY]["groups"], manifest[ARTIFACTS]["groups"]
    assert list(repository) == [
        "registry",
        "slice_specifications",
        "manifests",
        "text_corpus",
        "source_catalogue",
        "evaluation_sets",
    ]
    assert list(artifacts) == ["gallery", "calibration", "embedding_cache"]
    assert len(repository["slice_specifications"]["files"]) == 2
    assert sorted(repository["manifests"]["files"]) == [  # both manifests, each with its checksum sidecar
        "data/manifests/slice-0.1.0/MANIFEST_SHA256",
        "data/manifests/slice-0.1.0/manifest.jsonl",
        f"data/manifests/{spec.slice_id}/MANIFEST_SHA256",
        f"data/manifests/{spec.slice_id}/manifest.jsonl",
    ]
    assert len(repository["text_corpus"]["files"]) == 3 and len(repository["evaluation_sets"]["files"]) == 2
    assert "data/corpus/sources.json" in repository["source_catalogue"]["files"]
    assert len(artifacts["gallery"]["files"]) == 3 and len(artifacts["embedding_cache"]["files"]) == 3
    sidecar_checks = [check for check in manifest["checks"] if "checksum sidecar" in check["check"]]
    assert len(sidecar_checks) == 2 and all(check["ok"] for check in sidecar_checks)
    # the encoder is named with the checksum its build recorded; nothing called weights is hashed
    encoder, retriever = manifest["models"]
    assert (
        encoder["model_id"] == ENCODER and encoder["weights"] == WEIGHTS and encoder["hashed_here"] is False
    )
    assert retriever["weights"] is None and manifest["files"] == 20
    # what a report embeds keeps the code and the data apart, under different names and hashes
    provenance = evaluation_provenance(settings, spec, cases)
    assert provenance["evaluation_inputs"]["sha256"] == manifest["sha256"]
    assert provenance["source_snapshot"]["sha256"] != manifest["sha256"]
    assert "NOT the source-code fingerprint" in provenance["evaluation_inputs"]["kind"]
    assert (
        provenance["evaluation_inputs"][ARTIFACTS]["groups"]["calibration"]
        == artifacts["calibration"]["sha256"]
    )


def test_inconsistent_artifacts_fail_their_checks(world: tuple[Settings, SliceSpec, Path]) -> None:
    settings, spec, cases = world
    artifacts = Path("artifacts") / spec.slice_id
    _write(artifacts / "gallery" / "gallery_build.json", json.dumps({"model_id": "timm:another@224"}))
    manifest = collect_evaluation_inputs(settings, spec, cases)
    failed = {check["check"] for check in manifest["checks"] if not check["ok"]}
    assert failed == {
        "gallery, embedding cache and calibration name one encoder",
        "gallery and embedding cache record the same weights checksum",
    }
    (artifacts / "calibration.json").unlink()
    without = collect_evaluation_inputs(settings, spec, cases)
    assert not without["complete"] and f"artifacts/{spec.slice_id}/calibration.json" in without["missing"]
    assert not without["checks_ok"]


def _report(manifest: dict[str, Any], spec: SliceSpec, **changes: Any) -> dict[str, Any]:
    files = file_hashes(manifest)
    policy = {
        "dataset_manifest_sha256": files[f"data/manifests/{spec.slice_id}/manifest.jsonl"],
        "calibrated_at": "2026-11-09T17:36:58",
    }
    report: dict[str, Any] = {
        "generated_at": "2099-01-01T00:00:00Z",
        "slice_id": spec.slice_id,
        "encoder": ENCODER,
        "answer_set": {
            "path": "data\\corpus\\eval\\answers-0.1.0.json",
            "sha256": files["data/corpus/eval/answers-0.1.0.json"],
        },
        "policy": {"template": dict(policy), "grounded": dict(policy)},
        "provenance": {"source_snapshot": {"sha256": "f" * 64}},
    }
    report.update(changes)
    return report


def test_inputs_are_related_to_an_earlier_evaluation_by_what_it_recorded(
    world: tuple[Settings, SliceSpec, Path],
) -> None:
    settings, spec, cases = world
    manifest = collect_evaluation_inputs(settings, spec, cases)
    path = _write(Path("reports") / "evaluation.json", json.dumps(_report(manifest, spec)))
    relation = relation_to_evaluation(manifest, path, settings, spec)
    assert relation["consistent"] and relation["sha256"] == file_sha256(path)
    assert [row["match"] for row in relation["identifiers_recorded_in_the_evaluation"]] == [True] * 5
    assert relation["build_artifacts_modified_after_the_evaluation"] == []
    assert relation["source_snapshot_recorded_in_the_evaluation"] == "f" * 64
    assert relation["source_now_is_the_evaluated_source"] is False  # stated, never assumed
    assert "after the evaluation was written, not while it ran" in relation["statement"]

    # an artifact rebuilt after the evaluation is listed, and the relation is no longer consistent
    earlier = _write(path, json.dumps(_report(manifest, spec, generated_at="2000-01-01T00:00:00Z")))
    rebuilt = relation_to_evaluation(manifest, earlier, settings, spec)
    assert not rebuilt["consistent"] and len(rebuilt["build_artifacts_modified_after_the_evaluation"]) == 7

    # a different answer set, or a manifest another variant was run on, is a mismatch
    other = _report(
        manifest, spec, answer_set={"path": "data/corpus/eval/answers-0.1.0.json", "sha256": "0" * 64}
    )
    other["policy"]["grounded"]["dataset_manifest_sha256"] = "1" * 64
    mismatched = relation_to_evaluation(manifest, _write(path, json.dumps(other)), settings, spec)
    rows = {row["what"]: row["match"] for row in mismatched["identifiers_recorded_in_the_evaluation"]}
    assert not mismatched["consistent"] and rows["answer set SHA-256"] is False
    assert (
        rows["manifest SHA-256 in the policy metadata of every variant"] is False and rows["encoder"] is True
    )


def _product_report(manifest: dict[str, Any], spec: SliceSpec, cases: Path, lexicon: Path) -> dict[str, Any]:
    """A tourism product evaluation as ``evaluate-multilingual`` writes it (T2), reduced to what the relation
    reads (SYNTHETIC): question cases and lexicon with their hashes, and the inputs' fingerprint."""
    return {
        "generated_at": "2099-01-01T00:00:00Z",
        "slice_id": spec.slice_id,
        "encoder": ENCODER,
        "cases": {"path": cases.as_posix(), "version": "0.0.1", "sha256": file_sha256(cases)},
        # recorded with Windows separators, as a report written on Windows has it
        "lexicon": {
            "path": str(lexicon).replace("/", "\\"),
            "version": "0.0.1",
            "sha256": file_sha256(lexicon),
        },
        "provenance": {
            "source_snapshot": {"sha256": "f" * 64},
            "evaluation_inputs": {"sha256": manifest["sha256"]},
        },
    }


def test_a_product_evaluation_is_related_by_what_a_product_evaluation_records(
    world: tuple[Settings, SliceSpec, Path],
) -> None:
    """Tourism product T3: a product evaluation records no answer set, policy metadata or calibration time,
    so it was never consistent under the research rows. It is related by its own identifiers instead, and a
    research evaluation is related exactly as before (no kind, the same five rows)."""
    settings, spec, _answers = world
    cases = _write(Path("data") / "corpus" / "eval" / "multilingual-0.0.1.json", '{"cases": []}\n')
    lexicon = _write(Path("data") / "multilingual" / "question_lexicon.json", '{"version": "0.0.1"}\n')
    manifest = collect_evaluation_inputs(settings, spec, cases)
    report = _product_report(manifest, spec, cases, lexicon)
    path = _write(Path("reports") / "product.json", json.dumps(report))
    relation = relation_to_evaluation(manifest, path, settings, spec)
    rows = {row["what"]: row["match"] for row in relation["identifiers_recorded_in_the_evaluation"]}
    assert relation["kind"] == "tourism product evaluation" and relation["consistent"]
    assert rows == {
        "evaluation-input fingerprint recorded in the provenance": True,
        "question cases SHA-256": True,
        "question lexicon SHA-256": True,
        "encoder": True,
        "slice": True,
    }

    # inputs fingerprinted with another case file are not the evaluation's inputs
    other_inputs = collect_evaluation_inputs(settings, spec, Path("data/corpus/eval/answers-0.1.0.json"))
    elsewhere = relation_to_evaluation(other_inputs, path, settings, spec)
    first = elsewhere["identifiers_recorded_in_the_evaluation"][0]
    assert not elsewhere["consistent"] and first["match"] is False

    # a lexicon edited after the evaluation is a mismatch, and so is a missing one
    _write(lexicon, '{"version": "0.0.2"}\n')
    edited = relation_to_evaluation(manifest, path, settings, spec)
    rows = {row["what"]: row for row in edited["identifiers_recorded_in_the_evaluation"]}
    assert not edited["consistent"] and rows["question lexicon SHA-256"]["match"] is False
    lexicon.unlink()
    missing = relation_to_evaluation(manifest, path, settings, spec)
    rows = {row["what"]: row for row in missing["identifiers_recorded_in_the_evaluation"]}
    assert rows["question lexicon SHA-256"]["current"] is None and not missing["consistent"]

    # a research evaluation keeps its rows and gains no kind
    research = _write(Path("reports") / "research.json", json.dumps(_report(other_inputs, spec)))
    kept = relation_to_evaluation(other_inputs, research, settings, spec)
    assert "kind" not in kept and kept["consistent"]
    assert [row["what"] for row in kept["identifiers_recorded_in_the_evaluation"]] == [
        "answer set SHA-256",
        "manifest SHA-256 in the policy metadata of every variant",
        "calibration time",
        "encoder",
        "slice",
    ]


def test_a_malformed_product_report_is_compared_never_trusted(
    world: tuple[Settings, SliceSpec, Path], tmp_path: Path
) -> None:
    """Review of T3 (L9): a product report whose provenance is not a mapping, or that names a file outside the
    repository or an absolute path, gives an inconsistent relation; nothing outside the repository is read."""
    settings, spec, _answers = world
    cases = _write(Path("data") / "corpus" / "eval" / "multilingual-0.0.1.json", '{"cases": []}\n')
    lexicon = _write(Path("data") / "multilingual" / "question_lexicon.json", '{"version": "0.0.1"}\n')
    manifest = collect_evaluation_inputs(settings, spec, cases)
    outside = tmp_path.parent / "outside-the-repository.json"
    outside.write_text("{}", encoding="utf-8")
    variants = []
    for provenance in ("not a mapping", {"evaluation_inputs": ["not", "a", "mapping"]}, None):
        report = _product_report(manifest, spec, cases, lexicon)
        report["provenance"] = provenance
        variants.append(report)
    absolute = _product_report(manifest, spec, cases, lexicon)
    absolute["lexicon"]["path"] = str(outside.resolve())
    absolute["lexicon"]["sha256"] = file_sha256(outside)
    escaping = _product_report(manifest, spec, cases, lexicon)
    escaping["cases"]["path"] = "../outside-the-repository.json"
    variants += [absolute, escaping]
    for index, report in enumerate(variants):
        path = _write(Path("reports") / f"malformed-{index}.json", json.dumps(report))
        relation = relation_to_evaluation(manifest, path, settings, spec)
        assert relation["kind"] == "tourism product evaluation" and not relation["consistent"], index
    rows = {row["what"]: row for row in relation["identifiers_recorded_in_the_evaluation"]}
    assert rows["question cases SHA-256"]["current"] is None, "a path that leaves the repository is not read"

    # a malformed research report is compared the same way (post-fix review 5)
    research_inputs = collect_evaluation_inputs(settings, spec, Path("data/corpus/eval/answers-0.1.0.json"))
    malformed: list[dict[str, Any]] = [
        {"answer_set": "x"},
        {"policy": {"a": "x"}},
        {"policy": ["x"]},
        {"provenance": "x"},
        {"policy": None},
    ]
    for index, changes in enumerate(malformed):
        report = _report(research_inputs, spec)
        report.update(changes)
        path = _write(Path("reports") / f"research-malformed-{index}.json", json.dumps(report))
        relation = relation_to_evaluation(research_inputs, path, settings, spec)
        rows = {row["what"]: row for row in relation["identifiers_recorded_in_the_evaluation"]}
        assert "kind" not in relation and len(rows) == 5, changes
        if "policy" in changes:
            assert not relation["consistent"], "a policy without its metadata matches nothing"


def test_a_link_that_leads_out_of_the_repository_is_not_followed(
    world: tuple[Settings, SliceSpec, Path], tmp_path: Path
) -> None:
    """Review of T3: a product report may name a path inside the repository that is a symbolic link to a file
    outside it; the relation does not read that file (SYNTHETIC files). Skipped where the file system or the
    account cannot create symbolic links (Windows without the privilege); CI on Linux runs it."""
    settings, spec, _answers = world
    cases = _write(Path("data") / "corpus" / "eval" / "multilingual-0.0.1.json", '{"cases": []}\n')
    lexicon = _write(Path("data") / "multilingual" / "question_lexicon.json", '{"version": "0.0.1"}\n')
    outside = tmp_path.parent / "outside-the-repository-cases.json"
    outside.write_text('{"cases": ["outside"]}\n', encoding="utf-8")
    link = Path("data") / "corpus" / "eval" / "linked-cases.json"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("this file system or account cannot create symbolic links")
    manifest = collect_evaluation_inputs(settings, spec, cases)
    report = _product_report(manifest, spec, cases, lexicon)
    report["cases"] = {"path": link.as_posix(), "version": "0.0.1", "sha256": file_sha256(outside)}
    relation = relation_to_evaluation(
        manifest, _write(Path("reports") / "linked.json", json.dumps(report)), settings, spec
    )
    rows = {row["what"]: row for row in relation["identifiers_recorded_in_the_evaluation"]}
    assert rows["question cases SHA-256"]["current"] is None, "the link out of the repository was followed"
    assert not relation["consistent"]


def test_the_command_records_checks_and_binds(
    world: tuple[Settings, SliceSpec, Path],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, spec, cases = world
    for name, value in (
        ("REGISTRY_PATH", settings.registry_path),
        ("SLICE_SPEC_PATH", settings.slice_spec_path),
        ("MANIFESTS_DIR", settings.manifests_dir),
        ("CORPUS_DIR", settings.corpus_dir),
        ("CORPUS_SOURCES_PATH", settings.corpus_sources_path),
        ("ARTIFACTS_DIR", settings.artifacts_dir),
    ):
        monkeypatch.setenv(f"EYE_OF_RA_{name}", str(value))
    spec_path = str(REPOSITORY_ROOT / "data" / "slice" / "slice-0.2.0.json")
    arguments = ["evaluation-inputs", "--spec", spec_path, "--cases", str(cases)]
    recorded = Path("recorded.json")
    manifest = collect_evaluation_inputs(settings, spec, cases)
    report = _write(Path("evaluation.json"), json.dumps(_report(manifest, spec)))
    assert main([*arguments, "--out", str(recorded), "--evaluation", str(report)]) == 0
    printed = capsys.readouterr().out
    assert (
        "not the source snapshot" in printed and "not hashed here" in printed and "consistent with" in printed
    )
    written = json.loads(recorded.read_text(encoding="utf-8"))
    assert written["sha256"] == manifest["sha256"] and written["evaluation"]["consistent"] is True
    assert written["recorded_at"] and written["complete"] is True
    assert main([*arguments, "--check", str(recorded)]) == 0 and "SAME" in capsys.readouterr().out
    _write(Path("data") / "corpus" / "sources.json", '{"changed": true}\n')
    assert main([*arguments, "--check", str(recorded)]) == 1
    assert "changed: data/corpus/sources.json" in capsys.readouterr().out
    assert main([*arguments, "--check", "absent.json"]) == 2
    assert main([*arguments, "--evaluation", "absent.json"]) == 2


@pytest.mark.integration
def test_the_repository_inputs_of_this_repository_are_all_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(REPOSITORY_ROOT)
    settings = Settings(_env_file=None)
    spec = load_slice_spec(settings.slice_spec_path)
    manifest = collect_evaluation_inputs(settings, spec, Path("data/corpus/eval/answers-0.1.0.json"))
    groups = manifest[REPOSITORY]["groups"]
    assert "data/landmarks.json" in groups["registry"]["files"]
    assert len(groups["slice_specifications"]["files"]) >= 2 and len(groups["manifests"]["files"]) >= 4
    assert {"data/corpus/slice-0.2.0/chunks.jsonl", "data/corpus/slice-0.2.0/corpus.json"} <= set(
        groups["text_corpus"]["files"]
    )
    assert len(groups["evaluation_sets"]["files"]) == 2
    assert not [name for name in manifest["missing"] if not name.startswith("artifacts/")]
    sidecars = [check for check in manifest["checks"] if "checksum sidecar" in check["check"]]
    assert sidecars and all(check["ok"] for check in sidecars)  # the committed sidecars match their manifests
