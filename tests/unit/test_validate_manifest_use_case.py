"""Application use case with a stubbed schema check: line handling, counting and fail-closed reporting."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from eye_of_ra.application.validate_manifest import validate_manifest
from eye_of_ra.domain.records import ManifestLine
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from tests import synthetic


def accept_all(_record: Mapping[str, Any]) -> Sequence[str]:
    return []


def test_valid_pair_produces_ok_report_with_counts(registry: LandmarkRegistry) -> None:
    record = synthetic.admitted()
    report = validate_manifest(
        synthetic.lines([synthetic.candidate_for(record), record]), registry, accept_all
    )
    assert report.ok
    assert report.lines_total == report.lines_parsed == report.schema_valid == report.records_checked == 2
    assert report.stage_counts == {"candidate": 1, "admitted": 1}
    assert report.split_counts == {"unassigned": 1, "gallery": 1}
    assert report.to_dict()["ok"] is True


def test_unreadable_line_is_an_error(registry: LandmarkRegistry) -> None:
    lines = [ManifestLine(1, None, "invalid JSON: Expecting value (column 1)")]
    report = validate_manifest(lines, registry, accept_all)
    assert not report.ok
    assert report.issues[0].code == "MAN-JSON"
    assert report.lines_parsed == 0


def test_schema_violations_stop_a_record_before_semantic_checks(registry: LandmarkRegistry) -> None:
    def reject(_record: Mapping[str, Any]) -> Sequence[str]:
        return ["split: 'nowhere' is not one of [...]"]

    report = validate_manifest(synthetic.lines([synthetic.candidate()]), registry, reject)
    assert [issue.code for issue in report.issues] == ["MAN-SCHEMA"]
    assert report.schema_valid == 0
    assert report.records_checked == 0


def test_record_conversion_errors_are_reported(registry: LandmarkRegistry) -> None:
    report = validate_manifest(synthetic.lines([synthetic.candidate(split="nowhere")]), registry, accept_all)
    assert [issue.code for issue in report.issues] == ["MAN-RECORD"]


def test_empty_manifest_is_ok_with_a_warning(registry: LandmarkRegistry) -> None:
    report = validate_manifest([], registry, accept_all)
    assert report.ok
    assert report.warning_count == 1
    assert report.issues[0].code == "MAN-EMPTY"


def test_semantic_errors_fail_the_report(registry: LandmarkRegistry) -> None:
    report = validate_manifest(synthetic.lines([synthetic.admitted()]), registry, accept_all)
    assert not report.ok
    assert report.error_count == 1
    assert report.issues[0].code == "MAN-CANDIDATE-MISSING"
