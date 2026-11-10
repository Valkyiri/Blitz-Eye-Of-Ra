"""Gate 3 commands and the committed Gate 3 artifacts.

The command tests need no dataset: they exercise refusals that must happen before anything is read. The
artifact tests run only where the Milestone 9 result files exist (they are committed with the milestone) and
check that the preregistration, the ledger, the result, the report and the plots agree with one another."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.gate3_eval import DEFAULT_PLAN, DELEGATED, STAGES, acceptance_table
from eye_of_ra.application.gate3_plots import render_plots
from eye_of_ra.application.gate3_report import BLOCK_NAMES, check_blocks, render_blocks
from eye_of_ra.application.gate3_taxonomy import build_taxonomy
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.records import Split
from eye_of_ra.domain.split_access import (
    PURPOSE_GATE3,
    STATUS_COMPLETED,
    FrozenSplitGrant,
    preregistration_problems,
)
from eye_of_ra.interfaces import cli_gate3
from eye_of_ra.interfaces.cli import main

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / cli_gate3.RESULTS
REPORT = ROOT / cli_gate3.REPORT
PLOTS = ROOT / cli_gate3.PLOTS
PREREGISTRATION = ROOT / cli_gate3.PREREGISTRATION
LEDGER = ROOT / cli_gate3.LEDGER


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- commands -----------------------------------------------------------------------------------------------


@pytest.fixture
def protocol_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """The fixed locations of the protocol files, moved to a temporary folder for one test."""
    files = {
        "LEDGER": tmp_path / "ledger.json",
        "PREREGISTRATION": tmp_path / "preregistration.json",
        "RESULTS": tmp_path / "result.json",
    }
    for name, path in files.items():
        monkeypatch.setattr(cli_gate3, name, path)
    return files


def test_the_final_run_is_refused_without_a_preregistration_and_leaves_no_trace(
    protocol_files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    ledger, out = protocol_files["LEDGER"], protocol_files["RESULTS"]
    assert main(["gate3-evaluate", "--final"]) == cli_gate3.EXIT_USAGE
    assert "cannot be read" in capsys.readouterr().err
    assert not ledger.exists() and not out.exists()  # a refusal is not an access
    assert main(["gate3-evaluate", "--final", "--smoke", "2"]) == cli_gate3.EXIT_USAGE
    assert "whole test split" in capsys.readouterr().err and not ledger.exists()
    assert main(["gate3-evaluate", "--final", "--out", str(out)]) == cli_gate3.EXIT_USAGE
    assert "one fixed location" in capsys.readouterr().err and not ledger.exists()
    out.write_text("{}", encoding="utf-8")
    assert main(["gate3-evaluate", "--final"]) == cli_gate3.EXIT_USAGE
    assert "never overwritten" in capsys.readouterr().err and out.read_text(encoding="utf-8") == "{}"


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--split", "test"],
        ["--split", "holdout"],
        ["--split", "gallery"],
        ["--split", "val", "--final"],
        # The ledger and the preregistration have one location each: no argument moves them.
        ["--final", "--ledger", "elsewhere.json"],
        ["--final", "--preregistration", "elsewhere.json"],
    ],
)
def test_a_rehearsal_names_a_development_split_and_protocol_files_cannot_be_moved(
    arguments: list[str],
) -> None:
    """The test split is reached only through ``--final``; the holdout through nothing at all."""
    with pytest.raises(SystemExit) as raised:
        main(["gate3-evaluate", *arguments])
    assert raised.value.code == cli_gate3.EXIT_USAGE
    assert set(cli_gate3.REHEARSAL_SPLITS) == {Split.VAL.value, Split.CALIB.value}
    with pytest.raises(SystemExit):
        main(["gate3-preregister", "--ledger", "elsewhere.json"])


def test_a_preregistration_is_closed_once_the_test_split_was_accessed(
    protocol_files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    ledger, out = protocol_files["LEDGER"], protocol_files["PREREGISTRATION"]
    out.write_text("{}", encoding="utf-8")
    assert main(["gate3-preregister"]) == cli_gate3.EXIT_USAGE
    assert "--replace it only before test access" in capsys.readouterr().err
    ledger.write_text(
        json.dumps({"format_version": 1, "entries": [{"run_id": "earlier", "status": "failed"}]}),
        encoding="utf-8",
    )
    assert main(["gate3-preregister", "--replace"]) == cli_gate3.EXIT_USAGE
    assert "preregistration is closed" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == "{}"  # not replaced after an access, failed or not


def test_inputs_are_prepared_before_test_access_is_asked_for(tmp_path: Path) -> None:
    """Without built artifacts the preparation fails, and it fails before the ledger is touched."""
    settings = Settings(artifacts_dir=tmp_path / "artifacts")
    spec = load_slice_spec(settings.slice_spec_path)
    asked: list[str] = []

    def authorize() -> FrozenSplitGrant | None:
        asked.append("asked")
        return None

    with pytest.raises((OSError, ValueError)):
        cli_gate3.load_inputs(settings, spec, DEFAULT_PLAN, Split.VAL, authorize)
    assert asked == []


def test_the_report_command_refreshes_and_checks_tables_and_plots(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    if not RESULTS.is_file():
        pytest.skip("no Gate 3 result in this checkout")
    results, report, plots = tmp_path / "result.json", tmp_path / "report.md", tmp_path / "plots"
    results.write_bytes(RESULTS.read_bytes())
    base = ["gate3-report", "--results", str(results), "--report", str(report), "--plots", str(plots)]
    assert main(["gate3-report", "--results", str(results), "--blocks", str(report)]) == cli_gate3.EXIT_OK
    assert main([*base, "--check"]) == cli_gate3.EXIT_FAILED  # the tables are current, the plots are missing
    assert "missing plot: risk_coverage.svg" in capsys.readouterr().out
    assert main([*base, "--update"]) == cli_gate3.EXIT_OK
    assert main([*base, "--check"]) == cli_gate3.EXIT_OK and "RESULT: CURRENT" in capsys.readouterr().out
    document = json.loads(results.read_text(encoding="utf-8"))
    document["evaluation_seconds"] = -1.0
    results.write_text(json.dumps(document), encoding="utf-8")
    assert main([*base, "--check"]) == cli_gate3.EXIT_FAILED
    assert "stale block: run" in capsys.readouterr().out


# --- committed artifacts ------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def results() -> dict[str, Any]:
    if not RESULTS.is_file():
        pytest.skip("no Gate 3 result in this checkout")
    loaded: dict[str, Any] = json.loads(RESULTS.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="module")
def figures(results: dict[str, Any]) -> Path:
    """The report figures on disk. They are generated from the committed result and stay out of git
    (D-008, D-036), so a fresh checkout has none: a missing figure is written here exactly as
    ``gate3-report --update`` writes it. A figure that exists is never overwritten, so a stale or edited
    one still fails the comparisons below, and so does a rendering that differs from the manifest."""
    PLOTS.mkdir(parents=True, exist_ok=True)
    for name, content in render_plots(results).items():
        target = PLOTS / name
        if not target.exists():
            target.write_text(content, encoding="utf-8", newline="\n")
    return PLOTS


def test_the_result_is_the_one_preregistered_run_on_the_test_split(results: dict[str, Any]) -> None:
    assert (
        results["kind"] == "gate3_final" and results["is_result"] is True and results["smoke_limit"] is None
    )
    assert results["split"] == Split.TEST.value and results["stages_completed"] == list(STAGES)
    preregistration = json.loads(PREREGISTRATION.read_text(encoding="utf-8"))
    assert preregistration_problems(preregistration) == []
    assert results["preregistration"]["sha256"] == _sha256(PREREGISTRATION)
    assert results["frozen"] == preregistration["frozen"]  # the code and data that ran are the frozen ones
    assert (
        results["provenance"]["source_snapshot"]["sha256"]
        == preregistration["frozen"]["source_snapshot_sha256"]
    )
    assert (
        results["plan"] == preregistration["plan"] and results["production"] == preregistration["production"]
    )
    assert results["command"] == preregistration["command"] == cli_gate3.FINAL_COMMAND
    assert preregistration["registered_at"] < results["started_at"]  # frozen before the run, not after
    sizes = preregistration["split_sizes"]["test"]  # what the manifest holds is what was evaluated
    counts = results["recognition"]["variants"]["production"]["counts"]
    assert (counts["known"], counts["near_ood"], counts["far_ood"], counts["ambiguous"]) == (
        sizes["primary"],
        sizes["distractor_near"],
        sizes["distractor_far"],
        sizes["ambiguous"],
    )
    assert results["inputs"]["records_without_cached_vector"] == 0
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))["entries"]
    assert len(ledger) == 1, "the test split is accessed once"
    entry = ledger[0]
    assert entry["run_id"] == results["run_id"] and entry["purpose"] == PURPOSE_GATE3
    assert entry["status"] == STATUS_COMPLETED and entry["stages_completed"] == list(STAGES)
    assert entry["preregistration_sha256"] == _sha256(PREREGISTRATION)
    assert entry["result_sha256"] == _sha256(RESULTS)  # the result file is the one the run wrote
    # The command starts, prepares everything that needs no test data, and only then opens the access.
    assert results["started_at"] <= entry["started_at"] <= results["finished_at"] <= entry["finished_at"]


def test_the_plan_that_ran_is_the_plan_in_the_code(results: dict[str, Any]) -> None:
    """If this fails the code was changed after the evaluation: the result then documents an older plan, and
    the recorded source snapshot, not the current tree, identifies what ran."""
    assert results["plan"] == DEFAULT_PLAN.as_dict()


def test_stored_acceptance_and_taxonomy_follow_from_the_stored_stage_results(results: dict[str, Any]) -> None:
    plan = DEFAULT_PLAN
    assert acceptance_table(results, plan) == results["acceptance"]
    rebuilt = build_taxonomy(
        results,
        reference_recognition=plan.reference_recognition,
        reference_pipeline=plan.reference_pipeline,
        production_retriever=plan.production_retriever,
        k=plan.k,
        max_examples=plan.max_examples,
    )
    assert json.loads(json.dumps(rebuilt)) == results["error_taxonomy"]
    statuses = {row["id"]: row["status"] for row in results["acceptance"]}
    assert list(statuses) == [f"AC-{number}" for number in range(1, 15)]
    production = results["recognition"]["variants"][plan.reference_recognition]
    for table, total in (("near_ood_by_category", "near_ood"), ("far_ood_by_category", "far_ood")):
        # Every distractor is in exactly one category row: no acceptance is missing from the tables.
        assert sum(entry["n"] for entry in production[table].values()) == production["counts"][total]
    for identifier in ("AC-10", "AC-11", "AC-12", "AC-14"):
        assert statuses[identifier] == DELEGATED  # no human judged anything: never met, never failed


def test_every_evaluated_image_is_a_test_image(results: dict[str, Any]) -> None:
    """Rows and examples name images of the test split only. The check reads the test rows of the manifest;
    it does not look at the holdout to prove its absence."""
    settings = Settings()
    spec = load_slice_spec(ROOT / settings.slice_spec_path)
    manifest = ROOT / settings.manifests_dir / spec.slice_id / "manifest.jsonl"
    test_ids = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if '"split": "test"' in line or '"split":"test"' in line:
            test_ids.add(json.loads(line)["image_id"])
    named = {row["image_id"] for row in results["recognition"]["rows"]}
    named |= {row["image_id"] for row in results["images"]["variants"]["production"]["rows"]}
    named |= set(results["end_to_end"]["variants"]["production"]["matrix"])
    named |= {
        example["image_id"]
        for entry in results["error_taxonomy"]
        for example in entry["examples"]
        if "image_id" in example
    }
    assert named and named <= test_ids
    assert results["inputs"]["records_by_split"].keys() == {"calib", "gallery", "test"}


def test_the_report_tables_and_plots_are_generated_from_the_result(
    results: dict[str, Any], figures: Path
) -> None:
    text = REPORT.read_text(encoding="utf-8")
    assert check_blocks(text, render_blocks(results), required=BLOCK_NAMES) == []
    rendered = render_plots(results)
    assert sorted(path.name for path in figures.glob("*.svg")) == sorted(rendered)
    for name, content in rendered.items():
        assert (figures / name).read_text(encoding="utf-8") == content, name
        assert f"milestone_09_plots/{name}" in text  # every figure is shown in the report


def test_the_reproducibility_manifest_names_the_artifacts_as_they_are(
    results: dict[str, Any], figures: Path
) -> None:
    manifest = json.loads((ROOT / cli_gate3.MANIFEST).read_text(encoding="utf-8"))
    assert manifest["run"]["run_id"] == results["run_id"] and manifest["frozen"] == results["frozen"]
    assert manifest["environment"] == results["environment"] and manifest["environment"]["python"]
    assert manifest["resampling"]["seed"] == results["plan"]["bootstrap_seed"]
    assert manifest["resampling"]["replicates"] == results["plan"]["bootstrap_samples"]
    files = manifest["files"]
    expected = {cli_gate3.PREREGISTRATION, cli_gate3.LEDGER, cli_gate3.RESULTS, cli_gate3.REPORT}
    assert {item.as_posix() for item in expected} <= set(files)
    assert sum(1 for name in files if name.endswith(".svg")) == len(render_plots(results))
    for name, digest in files.items():
        assert _sha256(ROOT / name) == digest, f"{name} changed after the manifest was written"


def test_the_report_does_not_declare_gate_3_passed(results: dict[str, Any]) -> None:
    text = REPORT.read_text(encoding="utf-8")
    assert "Gate 3 is **not declared passed**" in text
    assert text.count("DELEGATED / PENDING") >= 6
    for forbidden in ("Gate 3 passed", "Gate 3 is passed", "Gate B passed", "Gate 2 passed"):
        assert forbidden not in text
    assert "Gate B remains **OPEN**" in text and "independent evaluation remains **OPEN**" in text
    assert results["run_id"] in text and results["preregistration"]["sha256"] in text


# --- real artifacts (gated) ---------------------------------------------------------------------------------


@pytest.mark.skipif(
    os.environ.get("EYE_OF_RA_RUN_MODEL_TESTS") != "1",
    reason="set EYE_OF_RA_RUN_MODEL_TESTS=1 to rehearse the batch on the real slice artifacts",
)
@pytest.mark.skipif(
    not (ROOT / "artifacts" / "slice-0.2.0" / "calibration.json").exists(),
    reason="slice-0.2.0 artifacts not built in this checkout",
)
def test_a_smoke_rehearsal_on_real_validation_images_runs_every_stage(tmp_path: Path) -> None:
    """One validation image per landmark through the whole batch: development data only. The ledger is not
    touched and neither the test split nor the holdout is loaded."""
    ledger_before = LEDGER.read_bytes() if LEDGER.exists() else None
    out = tmp_path / "rehearsal.json"
    assert main(["gate3-evaluate", "--split", "val", "--smoke", "1", "--out", str(out)]) == cli_gate3.EXIT_OK
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["kind"] == "gate3_rehearsal" and document["is_result"] is False
    assert document["split"] == "val" and document["stages_completed"] == list(STAGES)
    assert set(document["inputs"]["records_by_split"]) == {"calib", "gallery", "val"}
    assert document["preregistration"] is None and document["smoke_limit"] == 1
    variants = document["recognition"]["variants"]
    refit, stored = variants["nn_similarity_and_margin_refit"]["policy"], variants["production"]["policy"]
    # Thresholds refitted from the calibration split reproduce the calibration file.
    assert refit["threshold"] == pytest.approx(stored["threshold"], abs=1e-9)
    assert refit["min_margin"] == pytest.approx(stored["min_margin"], abs=1e-9)
    assert document["images"]["images"] == 4 and document["end_to_end"]["images"] == 4
    assert [row["id"] for row in document["acceptance"]] == [f"AC-{number}" for number in range(1, 15)]
    assert len(document["error_taxonomy"]) == 15 and document["environment"]["python"]
    blocks = tmp_path / "blocks.md"
    assert main(["gate3-report", "--results", str(out), "--blocks", str(blocks)]) == cli_gate3.EXIT_OK
    assert (
        check_blocks(blocks.read_text(encoding="utf-8"), render_blocks(document), required=BLOCK_NAMES) == []
    )
    assert (LEDGER.read_bytes() if LEDGER.exists() else None) == ledger_before
