"""The committed slice specification, and the real slice manifest and corpus when they exist locally."""

from __future__ import annotations

import hashlib
import json

import pytest

from eye_of_ra.adapters.corpus import read_corpus
from eye_of_ra.adapters.manifest_io import MANIFEST_SHA256_FILE, read_manifest_lines, read_manifest_records
from eye_of_ra.adapters.schema_checker import JsonSchemaChecker
from eye_of_ra.adapters.slice_loader import SliceSpecError, load_slice_spec
from eye_of_ra.application.validate_manifest import validate_manifest
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integration
SPEC_PATH = REPO_ROOT / "data" / "slice" / "slice-0.1.0.json"
MANIFEST = REPO_ROOT / "data" / "manifests" / "slice-0.1.0" / "manifest.jsonl"
CORPUS_DIR = REPO_ROOT / "data" / "corpus" / "slice-0.1.0"
M4_MINIMUMS = {"gallery": 20, "val": 5, "calib": 5, "test": 10}


def test_slice_spec_references_shortlisted_identities_and_registered_distractors(
    registry: LandmarkRegistry,
) -> None:
    spec = load_slice_spec(SPEC_PATH)
    assert 3 <= len(spec.landmarks) <= 5
    for landmark in spec.landmarks:
        entry = registry.landmark(landmark.landmark_id)
        assert entry is not None and entry.is_recognition_target, landmark.landmark_id
        assert entry.selection_status.value == "shortlisted", "slice avoids at-risk identities"
    for distractor in spec.distractors:
        if distractor.label_status.value == "distractor_near":
            assert distractor.category in registry.near_ood_categories, distractor.category
    for ambiguous in spec.ambiguous:
        assert registry.site(ambiguous.site_id) is not None


def test_invalid_slice_spec_is_rejected(tmp_path: object) -> None:
    path = SPEC_PATH.parent / "does-not-exist.json"
    with pytest.raises(SliceSpecError):
        load_slice_spec(path)


@pytest.mark.skipif(not MANIFEST.exists(), reason="slice manifest not collected in this checkout")
def test_collected_slice_manifest_validates(
    registry: LandmarkRegistry, schema_check: JsonSchemaChecker
) -> None:
    report = validate_manifest(read_manifest_lines(MANIFEST), registry, schema_check)
    assert report.ok, [issue.render() for issue in report.issues][:20]
    assert report.stage_counts.get("admitted", 0) > 0


@pytest.mark.skipif(not MANIFEST.exists(), reason="slice manifest not collected in this checkout")
def test_collected_slice_meets_m4_minimums_once_split() -> None:
    records = read_manifest_records(MANIFEST)
    spec = load_slice_spec(SPEC_PATH)
    assigned = [
        r
        for r in records
        if r.get("record_stage") == "admitted" and r.get("split") not in (None, "unassigned")
    ]
    if not assigned:
        pytest.skip("splits not assigned yet")
    for landmark in spec.landmark_ids:
        for split, minimum in M4_MINIMUMS.items():
            count = sum(1 for r in assigned if r.get("landmark_id") == landmark and r["split"] == split)
            assert count >= minimum, f"{landmark} {split}: {count} < {minimum}"
        test_groups = {
            r["source_group_id"]
            for r in assigned
            if r.get("landmark_id") == landmark and r["split"] == "test"
        }
        assert len(test_groups) >= 2, landmark
    near = sum(1 for r in assigned if r["label_status"] == "distractor_near")
    far = sum(1 for r in assigned if r["label_status"] == "distractor_far")
    assert near >= 50 and far >= 50
    assert all(r.get("label_confidence") == "certain" for r in assigned if r["split"] == "gallery")


@pytest.mark.skipif(not CORPUS_DIR.exists(), reason="slice corpus not built in this checkout")
def test_collected_corpus_covers_every_slice_landmark_with_provenance() -> None:
    spec = load_slice_spec(SPEC_PATH)
    chunks = read_corpus(CORPUS_DIR)
    meta = json.loads((CORPUS_DIR / "corpus.json").read_text(encoding="utf-8"))
    assert meta["license"] == "CC-BY-SA-4.0"
    for landmark_id in spec.landmark_ids:
        mine = [chunk for chunk in chunks if chunk.landmark_id == landmark_id]
        assert mine, landmark_id
        assert all(
            chunk.source_url.startswith("https://en.wikipedia.org/") and "oldid=" in chunk.source_url
            for chunk in mine
        )
        assert all(chunk.attribution_text and chunk.license == "CC-BY-SA-4.0" for chunk in mine)


@pytest.mark.skipif(not MANIFEST.exists(), reason="slice manifest not collected in this checkout")
def test_collected_manifest_checksum_matches_the_file_bytes_on_this_platform() -> None:
    data = MANIFEST.read_bytes()
    recorded = (MANIFEST.parent / MANIFEST_SHA256_FILE).read_text(encoding="utf-8").split()
    assert recorded == [hashlib.sha256(data).hexdigest(), MANIFEST.name]
    assert b"\r" not in data, "manifest must be written with LF line endings on every platform"
