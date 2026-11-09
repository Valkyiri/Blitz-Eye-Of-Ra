"""Regression tests against the real data/landmarks.json and its loader."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from eye_of_ra.adapters.registry_loader import RegistryLoadError, load_registry
from eye_of_ra.application.validate_registry import validate_registry
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from tests.conftest import REGISTRY_PATH

pytestmark = pytest.mark.integration


def test_committed_registry_is_internally_consistent(registry: LandmarkRegistry) -> None:
    report = validate_registry(registry)
    assert report.ok, [issue.render() for issue in report.issues]
    assert (report.regions, report.sites, report.confusable_groups, report.landmarks) == (10, 29, 8, 37)
    assert (report.recognition_targets, report.reserve) == (28, 9)


def test_committed_registry_exposes_near_ood_categories(registry: LandmarkRegistry) -> None:
    assert "Category:Al-Rifa'i Mosque" in registry.near_ood_categories
    assert "Category:Red Pyramid" in registry.near_ood_categories  # reserve identity
    assert "Category:Edfu Temple" not in registry.near_ood_categories  # shortlisted identity


def test_missing_registry_file_is_a_load_error(tmp_path: Path) -> None:
    with pytest.raises(RegistryLoadError, match="cannot read"):
        load_registry(tmp_path / "absent.json")


def test_unknown_field_in_registry_is_a_load_error(tmp_path: Path) -> None:
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    data["landmarks"][0]["coordinates"] = [29.9, 31.1]
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RegistryLoadError, match="structural error"):
        load_registry(path)


def test_invalid_enum_value_in_registry_is_a_load_error(tmp_path: Path) -> None:
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    data["landmarks"][0]["selection"]["status"] = "maybe"
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RegistryLoadError, match="selection"):
        load_registry(path)


def test_semantic_inconsistency_in_registry_is_reported_not_raised(tmp_path: Path) -> None:
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    data["landmarks"][0]["commons"]["raw_total"] += 1
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    report = validate_registry(load_registry(path))
    assert not report.ok
    assert {issue.code for issue in report.issues} == {"REG-LM-RAW-TOTAL"}
