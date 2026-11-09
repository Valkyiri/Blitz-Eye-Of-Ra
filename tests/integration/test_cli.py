"""End-to-end CLI runs against the real registry and schema with SYNTHETIC manifests written to tmp_path."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from eye_of_ra.interfaces import cli
from tests import synthetic
from tests.conftest import REGISTRY_PATH, SCHEMA_PATH

pytestmark = pytest.mark.integration


def run_cli(*args: str) -> tuple[int, str, str]:
    import io  # noqa: PLC0415 - local import keeps the helper self-contained
    from contextlib import redirect_stderr, redirect_stdout  # noqa: PLC0415

    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


def test_validate_registry_on_committed_file_passes() -> None:
    code, out, _ = run_cli("validate-registry", "--registry", str(REGISTRY_PATH))
    assert code == cli.EXIT_OK
    assert "RESULT: OK" in out
    assert "37 landmarks" in out


def test_validate_registry_json_output_is_machine_readable() -> None:
    code, out, _ = run_cli("validate-registry", "--registry", str(REGISTRY_PATH), "--json")
    assert code == cli.EXIT_OK
    assert json.loads(out)["counts"]["landmarks"] == 37


def test_valid_manifest_passes(tmp_path: Path) -> None:
    record = synthetic.admitted()
    distractor = synthetic.near_distractor()
    manifest = synthetic.write_jsonl(
        tmp_path / "manifest.jsonl",
        [synthetic.candidate_for(record), record, synthetic.candidate_for(distractor), distractor],
    )
    report_path = tmp_path / "report.json"
    code, out, _ = run_cli(
        "validate-manifest",
        str(manifest),
        "--registry",
        str(REGISTRY_PATH),
        "--schema",
        str(SCHEMA_PATH),
        "--report",
        str(report_path),
    )
    assert code == cli.EXIT_OK, out
    assert "RESULT: OK" in out
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["records_checked"] == 4


def test_non_commercial_admitted_record_fails_at_the_schema_layer(tmp_path: Path) -> None:
    record = synthetic.admitted(license_raw="CC BY-NC 2.0")
    manifest = synthetic.write_jsonl(tmp_path / "manifest.jsonl", [synthetic.candidate_for(record), record])
    code, out, _ = run_cli(
        "validate-manifest", str(manifest), "--registry", str(REGISTRY_PATH), "--schema", str(SCHEMA_PATH)
    )
    assert code == cli.EXIT_VALIDATION_FAILED
    assert "MAN-SCHEMA" in out
    assert "RESULT: FAILED" in out


def test_negated_public_domain_string_with_hand_set_class_fails_end_to_end(tmp_path: Path) -> None:
    """Gate 1 review regression: the schema accepts the record shape; the semantic layer must reject it."""
    forged = synthetic.candidate(license_raw="Not public domain")
    forged.update({"license_class": "public_domain", "license": "PDM-1.0", "obligations": []})
    manifest = synthetic.write_jsonl(tmp_path / "manifest.jsonl", [forged])
    code, out, _ = run_cli(
        "validate-manifest", str(manifest), "--registry", str(REGISTRY_PATH), "--schema", str(SCHEMA_PATH)
    )
    assert code == cli.EXIT_VALIDATION_FAILED
    assert "MAN-LICENSE-CLASS" in out
    assert "MAN-LICENSE-ID" in out
    assert "RESULT: FAILED" in out


def test_probable_label_in_gallery_fails(tmp_path: Path) -> None:
    record = synthetic.admitted(label_confidence="probable")
    manifest = synthetic.write_jsonl(tmp_path / "manifest.jsonl", [synthetic.candidate_for(record), record])
    code, out, _ = run_cli(
        "validate-manifest", str(manifest), "--registry", str(REGISTRY_PATH), "--schema", str(SCHEMA_PATH)
    )
    assert code == cli.EXIT_VALIDATION_FAILED
    assert "MAN-SCHEMA" in out and "certain" in out


def test_semantic_failure_is_reported_with_its_code(tmp_path: Path) -> None:
    record = synthetic.admitted(site_id="site_kom_ombo")
    manifest = synthetic.write_jsonl(tmp_path / "manifest.jsonl", [synthetic.candidate_for(record), record])
    code, out, _ = run_cli(
        "validate-manifest",
        str(manifest),
        "--registry",
        str(REGISTRY_PATH),
        "--schema",
        str(SCHEMA_PATH),
        "--json",
    )
    assert code == cli.EXIT_VALIDATION_FAILED
    assert any("MAN-SITE-MISMATCH" in issue for issue in json.loads(out)["issues"])


def test_malformed_json_line_is_reported(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text('{"candidate_id": \n[1, 2]\n', encoding="utf-8")
    code, out, _ = run_cli(
        "validate-manifest", str(manifest), "--registry", str(REGISTRY_PATH), "--schema", str(SCHEMA_PATH)
    )
    assert code == cli.EXIT_VALIDATION_FAILED
    assert out.count("MAN-JSON") == 2


def test_missing_manifest_is_a_usage_error(tmp_path: Path) -> None:
    code, _, err = run_cli(
        "validate-manifest", str(tmp_path / "absent.jsonl"), "--registry", str(REGISTRY_PATH)
    )
    assert code == cli.EXIT_USAGE
    assert "error:" in err


def test_invalid_registry_blocks_manifest_validation(tmp_path: Path) -> None:
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    data["selection_summary"]["reserve"] = 0
    broken = tmp_path / "registry.json"
    broken.write_text(json.dumps(data), encoding="utf-8")
    manifest = synthetic.write_jsonl(tmp_path / "manifest.jsonl", [synthetic.candidate()])
    code, out, err = run_cli(
        "validate-manifest", str(manifest), "--registry", str(broken), "--schema", str(SCHEMA_PATH)
    )
    assert code == cli.EXIT_VALIDATION_FAILED
    assert "refusing" in err
    assert "REG-SUMMARY-STATUS" in out


def test_missing_schema_file_is_a_usage_error(tmp_path: Path) -> None:
    manifest = synthetic.write_jsonl(tmp_path / "manifest.jsonl", [synthetic.candidate()])
    code, _, err = run_cli(
        "validate-manifest",
        str(manifest),
        "--registry",
        str(REGISTRY_PATH),
        "--schema",
        str(tmp_path / "no.json"),
    )
    assert code == cli.EXIT_USAGE
    assert "cannot load schema" in err


def test_invalid_schema_file_is_a_usage_error(tmp_path: Path) -> None:
    schema = tmp_path / "schema.json"
    schema.write_text('{"type": "not-a-type"}', encoding="utf-8")
    manifest = synthetic.write_jsonl(tmp_path / "manifest.jsonl", [synthetic.candidate()])
    code, _, err = run_cli(
        "validate-manifest", str(manifest), "--registry", str(REGISTRY_PATH), "--schema", str(schema)
    )
    assert code == cli.EXIT_USAGE
    assert "schema" in err


def test_console_encoding_is_made_tolerant_before_any_output(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, str]] = []

    class Stream:
        def reconfigure(self, **kwargs: str) -> None:
            calls.append(kwargs)

    monkeypatch.setattr(sys, "stdout", Stream())
    monkeypatch.setattr(sys, "stderr", object())  # a stream without reconfigure is left alone
    cli.tolerate_console_encoding()
    assert calls == [{"errors": "backslashreplace"}]


def test_normalize_urls_repairs_a_manifest_in_place_and_validates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = synthetic.admitted(item='File:Synthetic Fort "قلعة" (Alexandrie, Égypte).jpg')
    twin = synthetic.candidate_for(record)
    assert not record["source_url"].isascii()
    manifest_dir = tmp_path / "slice-0.1.0"
    manifest_dir.mkdir()
    synthetic.write_jsonl(manifest_dir / "manifest.jsonl", [twin, record])
    monkeypatch.setenv("EYE_OF_RA_MANIFESTS_DIR", str(tmp_path))
    spec = "data/slice/slice-0.1.0.json"  # the manifest directory above is named after this slice id

    code, out, err = run_cli("normalize-urls", "--spec", spec)
    assert code == cli.EXIT_OK, out + err
    assert '"records_changed": 2' in out and "manifest validation: OK (2 records)" in out
    repaired = [
        json.loads(line)
        for line in (manifest_dir / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert all(r["source_url"].isascii() for r in repaired)
    assert repaired[1]["source_url"].endswith(
        "File:Synthetic_Fort_%22%D9%82%D9%84%D8%B9%D8%A9%22_(Alexandrie,_%C3%89gypte).jpg"
    )
    for old, new in zip([twin, record], repaired, strict=True):
        assert {k: v for k, v in new.items() if k != "source_url"} == {
            k: v for k, v in old.items() if k != "source_url"
        }
    assert (manifest_dir / "MANIFEST_SHA256").exists()
    again, out, _ = run_cli("normalize-urls", "--spec", spec)
    assert again == cli.EXIT_OK and '"records_changed": 0' in out
