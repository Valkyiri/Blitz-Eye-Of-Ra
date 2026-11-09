"""Collection, review and split assignment on SYNTHETIC sources; every produced record must pass the real
schema and registry-aware validator."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.image_store import ImageStore, PillowDecoder
from eye_of_ra.adapters.schema_checker import JsonSchemaChecker
from eye_of_ra.application.assign_splits import assign_splits, frozen_assignment
from eye_of_ra.application.collect_slice import collect_slice, collection_targets
from eye_of_ra.application.review import ReviewDecision, apply_review, parse_review
from eye_of_ra.application.validate_manifest import validate_manifest
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.records import ExclusionReason, ManifestLine, Split
from eye_of_ra.domain.slice import AmbiguousSource, DistractorSource, SliceLandmark, SliceSpec
from eye_of_ra.domain.sources import SourceFile
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from tests import fakes

LANDMARK = "lm_qaitbay_citadel"
SPEC = SliceSpec(
    slice_id="slice-test",
    dataset_version="0.9.0",
    seed=11,
    per_identity_target=12,
    landmarks=(SliceLandmark(LANDMARK, ("Category:Fort",), "Citadel of Qaitbay", "synthetic"),),
    distractors=(
        DistractorSource("Category:Ramesseum", fakes.LabelStatus.DISTRACTOR_NEAR, 4),
        DistractorSource("Category:Coffee cups", fakes.LabelStatus.DISTRACTOR_FAR, 4, "objects"),
    ),
    ambiguous=(AmbiguousSource("Category:Giza pyramid complex", "site_giza_necropolis", 2),),
    title_exclusions=("map", "drawing"),
    min_year=1950,
    min_side_px=512,
)
DECODER = PillowDecoder(
    max_bytes=5_000_000, max_pixels=50_000_000, allowed_mimes=("image/jpeg", "image/png", "image/webp")
)


def _fort_files() -> list[SourceFile]:
    """Problem files are listed first so every filter is exercised before the target count is reached."""
    files = [
        fakes.source_file("File:Fort NC.jpg", license_raw="CC BY-NC 2.0"),
        fakes.source_file("File:Fort unknown license.jpg", license_raw="Copyrighted free use"),
        fakes.source_file("File:Fort map.png", mime="image/png"),
        fakes.source_file("File:Fort tiny.jpg", width=300, height=200),
        fakes.source_file("File:Fort old.jpg", date_original="1932-01-01"),
        fakes.source_file("File:Fort 1899 view.jpg", date_original=None),
        fakes.source_file("File:Fort vector.svg", mime="image/svg+xml"),
        fakes.source_file("File:Fort broken.jpg"),
        fakes.source_file("File:Fort 0.jpg", artist="Photographer 0", date_original="2022-01-10 09:00:00"),
        fakes.source_file("File:Fort duplicate.jpg", sha1="sha1-File:Fort 0.jpg"),
    ]
    files += [
        fakes.source_file(
            UNICODE_TITLE if i == 11 else f"File:Fort {i}.jpg",
            artist=f"Photographer {i % 6}",
            date_original=f"2022-0{1 + i % 9}-10 09:00:00",
        )
        for i in range(1, 12)
    ]
    return files


UNICODE_TITLE = 'File:Fort 11 – قلعة "Qaitbay" (Alexandrie, Égypte).jpg'  # noqa: RUF001 - en dash on purpose


def _source() -> fakes.FakeFileSource:
    fort_files = _fort_files()
    near = [fakes.source_file(f"File:Ramesseum {i}.jpg", artist=f"Near {i}") for i in range(4)]
    far = [fakes.source_file(f"File:Cup {i}.jpg", artist=f"Far {i}", license_raw="CC0") for i in range(4)]
    ambiguous = [fakes.source_file(f"File:Giza skyline {i}.jpg", artist=f"Amb {i}") for i in range(2)]
    payloads: dict[str, bytes] = {}
    for index, file in enumerate(fort_files):
        payloads[file.download_url] = fakes.landmark_jpeg(LANDMARK, seed=index)
    for index, file in enumerate(near + far + ambiguous):
        payloads[file.download_url] = fakes.distractor_jpeg(seed=100 + index)
    broken = next(file for file in fort_files if file.title == "File:Fort broken.jpg")
    return fakes.FakeFileSource(
        listings={
            "Category:Fort": fort_files,
            "Category:Ramesseum": near,
            "Category:Coffee cups": far,
            "Category:Giza pyramid complex": ambiguous,
        },
        payloads=payloads,
        failures={broken.download_url},
    )


def _collect(tmp_path: Path, registry: LandmarkRegistry) -> tuple[list[dict[str, Any]], Any]:
    return collect_slice(
        SPEC,
        registry,
        _source(),
        DECODER,
        ImageStore(tmp_path / "store"),
        LicenseTable(),
        allowed_mimes=("image/jpeg", "image/png", "image/webp"),
        labeler="collector:test",
        today="2026-11-09",
    )


def _validate(
    records: list[dict[str, Any]], registry: LandmarkRegistry, schema_check: JsonSchemaChecker
) -> Any:
    lines = [ManifestLine(i, record) for i, record in enumerate(records, start=1)]
    return validate_manifest(lines, registry, schema_check)


def test_collection_targets_reject_unregistered_near_ood(registry: LandmarkRegistry) -> None:
    bad = replace(
        SPEC, distractors=(DistractorSource("Category:Nowhere", fakes.LabelStatus.DISTRACTOR_NEAR, 1),)
    )
    with pytest.raises(ValueError, match="not registered"):
        collection_targets(bad, registry)


def test_collection_applies_every_protocol_filter_and_passes_the_validator(
    tmp_path: Path, registry: LandmarkRegistry, schema_check: JsonSchemaChecker
) -> None:
    records, stats = _collect(tmp_path, registry)
    reasons = {
        record["source_item_id"]: record.get("exclusion_reason")
        for record in records
        if record.get("exclusion_reason")
    }
    assert reasons["File:Fort NC.jpg"] == ExclusionReason.LICENSE_EXCLUDED.value
    assert reasons["File:Fort unknown license.jpg"] == ExclusionReason.LICENSE_UNVERIFIED.value
    assert reasons["File:Fort map.png"] == ExclusionReason.NOT_PHOTOGRAPH.value
    assert reasons["File:Fort tiny.jpg"] == ExclusionReason.LOW_RESOLUTION.value
    assert reasons["File:Fort old.jpg"] == ExclusionReason.HISTORIC_PRE_1950.value
    assert reasons["File:Fort 1899 view.jpg"] == ExclusionReason.HISTORIC_PRE_1950.value
    assert reasons["File:Fort vector.svg"] == ExclusionReason.NOT_PHOTOGRAPH.value
    assert reasons["File:Fort duplicate.jpg"] == ExclusionReason.DUPLICATE.value
    assert reasons["File:Fort broken.jpg"] == ExclusionReason.OUT_OF_SCOPE.value
    assert stats.admitted[LANDMARK] == 12 and stats.download_failures == 1
    admitted = [record for record in records if record["record_stage"] == "admitted"]
    assert {record["label_status"] for record in admitted} == {
        "primary",
        "distractor_near",
        "distractor_far",
        "ambiguous",
    }
    assert all(
        record["label_confidence"] == "probable" for record in admitted if record["label_status"] == "primary"
    )
    assert all(
        record["license_review_ref"] == "D-018"
        for record in admitted
        if record["license_class"] == "reciprocal"
    )
    unicode_record = next(record for record in admitted if record["source_item_id"] == UNICODE_TITLE)
    assert (
        unicode_record["source_url"].isascii() and "%D9%82%D9%84%D8%B9%D8%A9" in unicode_record["source_url"]
    )
    report = _validate(records, registry, schema_check)
    assert report.ok, [issue.render() for issue in report.issues]


def test_review_then_splits_produce_a_valid_group_disjoint_manifest(
    tmp_path: Path, registry: LandmarkRegistry, schema_check: JsonSchemaChecker
) -> None:
    records, _ = _collect(tmp_path, registry)
    admitted = [record for record in records if record["record_stage"] == "admitted"]
    decisions = {
        record["image_id"]: ReviewDecision("keep", view_type=fakes.ViewType.EXTERIOR_WIDE)
        for record in admitted
    }
    victim = next(record for record in admitted if record["label_status"] == "primary")
    decisions[victim["image_id"]] = ReviewDecision("exclude", reason=ExclusionReason.NOT_PHOTOGRAPH)
    decisions["img_ffffffffffffffff"] = ReviewDecision("keep")
    reviewed, stats = apply_review(records, decisions, "reviewer:test", "2026-11-09")
    assert stats.kept == len(admitted) - 1 and stats.excluded["not_photograph"] == 1
    assert stats.unknown_image_ids == ["img_ffffffffffffffff"] and stats.still_unreviewed == 0
    assert sum(1 for record in reviewed if record["candidate_id"] == victim["candidate_id"]) == 1
    assert _validate(reviewed, registry, schema_check).ok
    # The review file is cumulative: re-applying it resolves the demoted record through its sha256.
    del decisions["img_ffffffffffffffff"]
    reapplied, again = apply_review(
        [dict(record) for record in reviewed], decisions, "reviewer:test", "2026-11-09"
    )
    assert again.unknown_image_ids == [] and again.already_excluded == 1 and again.kept == stats.kept
    assert reapplied == reviewed

    split_records, report = assign_splits(reviewed, SPEC)
    validation = _validate(split_records, registry, schema_check)
    assert validation.ok, [issue.render() for issue in validation.issues]
    per_split = report.per_landmark[LANDMARK]
    assert per_split["gallery"] >= 1 and per_split["test"] >= 1
    assert report.groups_per_landmark[LANDMARK]["test"] >= 2
    assert set(report.distractors["distractor_near"]) <= {"calib", "test"}
    assert report.ambiguous == {"test": 2}
    gallery_groups = {r["source_group_id"] for r in split_records if r.get("split") == Split.GALLERY.value}
    test_groups = {
        r["source_group_id"]
        for r in split_records
        if r.get("split") == Split.TEST.value and r.get("landmark_id")
    }
    assert not (gallery_groups & test_groups)


def test_near_duplicates_across_splits_are_excluded(tmp_path: Path, registry: LandmarkRegistry) -> None:
    records, _ = _collect(tmp_path, registry)
    admitted = [record for record in records if record["label_status"] == "primary"]
    decisions = {record["image_id"]: ReviewDecision("keep") for record in admitted}
    reviewed, _ = apply_review(records, decisions, "reviewer:test", "2026-11-09")
    primaries = [record for record in reviewed if record.get("label_status") == "primary"]
    primaries[1]["phash"] = primaries[0]["phash"]
    primaries[1]["source_group_id"] = "wikimedia_commons:someone else entirely"
    split_records, report = assign_splits(reviewed, SPEC)
    survivors = [
        r
        for r in split_records
        if r.get("phash") == primaries[0]["phash"] and r["record_stage"] == "admitted"
    ]
    assert report.near_duplicates_excluded + len(survivors) >= 1
    assert len(survivors) <= 1 or len({r["split"] for r in survivors}) == 1


def test_parse_review_validates_actions() -> None:
    labeler, decisions = parse_review(
        {
            "labeler": "r",
            "decisions": {
                "img_1": {"action": "keep", "view_type": "facade"},
                "img_2": {"action": "exclude", "reason": "duplicate"},
            },
        }
    )
    assert labeler == "r" and decisions["img_1"].view_type is fakes.ViewType.FACADE
    with pytest.raises(DomainError):
        parse_review({"labeler": "r", "decisions": {"img_3": {"action": "exclude"}}})
    with pytest.raises(DomainError):
        parse_review({"decisions": {}})


def _minimal_record(image_id: str, group: str, status: str, landmark_id: str | None = None) -> dict[str, Any]:
    """Only the fields assign_splits reads; synthetic hashes."""
    return {
        "candidate_id": f"cand_{image_id[4:]}",
        "image_id": image_id,
        "record_stage": "admitted",
        "review_status": "reviewed",
        "label_status": status,
        "label_confidence": "certain" if status == "primary" else None,
        "landmark_id": landmark_id,
        "source_group_id": group,
        "session_id": f"{group}:2024-01-01",
        "sha256": image_id[4:] * 4,
        "phash": None,
    }


def test_frozen_dominant_gallery_group_is_kept_and_reported_as_a_cap_violation() -> None:
    """Rule 7 (frozen images never move) can conflict with rule 4 (40 % cap); the assignment then keeps the
    frozen images and the report names the violation so Gate B fails on it instead of hiding it."""
    records: list[dict[str, Any]] = []
    counter = 0

    def add(group: str, split: str, count: int) -> None:
        nonlocal counter
        for _ in range(count):
            counter += 1
            record = _minimal_record(f"img_{counter:016x}", group, "primary", LANDMARK)
            record["split"] = split
            records.append(record)

    add("big", "gallery", 20)  # a previous version placed 20 of its 26 gallery images from one group
    for name in ("a", "b", "c"):
        add(name, "gallery", 2)
    for split in ("val", "calib"):
        for n in range(2):
            add(f"{split}{n}", split, 3)
    for n in range(3):
        add(f"test{n}", "test", 4)
    frozen, frozen_images = frozen_assignment(records)
    counter = 1000
    for n in range(4):
        add(f"new{n}", "unassigned", 3)
    second, report = assign_splits(records, SPEC, frozen=frozen, frozen_images=frozen_images, holdout=True)
    assert all(r["split"] == "gallery" for r in second if r["source_group_id"] == "big")
    assert len(report.gallery_cap_violations) == 1
    violation = report.gallery_cap_violations[0]
    assert violation["landmark_id"] == LANDMARK and violation["group"] == "big"
    assert violation["images"] == 20 and violation["gallery"] >= 26 and violation["share"] > 0.4
    assert "gallery_cap_violations" in report.to_dict()


def test_a_group_shared_across_identities_distractors_and_ambiguous_never_straddles_splits() -> None:
    spec = replace(
        SPEC,
        landmarks=(
            SliceLandmark("lm_great_sphinx", ("Category:A",), "Great Sphinx of Giza", "synthetic"),
            SliceLandmark(LANDMARK, ("Category:Fort",), "Citadel of Qaitbay", "synthetic"),
        ),
    )
    records: list[dict[str, Any]] = []
    counter = 0

    def add(group: str, status: str, landmark_id: str | None, count: int) -> None:
        nonlocal counter
        for _ in range(count):
            counter += 1
            records.append(_minimal_record(f"img_{counter:016x}", group, status, landmark_id))

    for landmark_id in ("lm_great_sphinx", LANDMARK):
        add("shared", "primary", landmark_id, 6)
        for index in range(6):
            add(f"{landmark_id}-g{index}", "primary", landmark_id, 3)
    add("shared", "distractor_near", None, 2)
    for index in range(4):
        add(f"near-{index}", "distractor_near", None, 2)
    add("shared", "ambiguous", None, 2)
    add("amb-other", "ambiguous", None, 2)

    assigned, report = assign_splits(records, spec)
    by_group: dict[str, set[str]] = {}
    for record in assigned:
        if record["split"] != Split.UNASSIGNED.value:
            by_group.setdefault(record["source_group_id"], set()).add(record["split"])
    assert all(len(splits) == 1 for splits in by_group.values()), by_group
    shared_split = next(iter(by_group["shared"]))
    shared_distractors = {
        record["split"]
        for record in assigned
        if record["source_group_id"] == "shared" and record["label_status"] == "distractor_near"
    }
    shared_ambiguous = {
        record["split"]
        for record in assigned
        if record["source_group_id"] == "shared" and record["label_status"] == "ambiguous"
    }
    if shared_split in {"calib", "test"}:
        assert shared_distractors == {shared_split}
    else:
        assert shared_distractors == {"unassigned"}
    assert shared_ambiguous == ({"test"} if shared_split == "test" else {"unassigned"})
    assert report.groups_per_landmark[LANDMARK]["test"] >= 2
    assert set(report.shortfalls) <= {"lm_great_sphinx", LANDMARK}  # tiny synthetic set is below M4 minimums


def test_frozen_extension_never_moves_old_groups_and_holdout_takes_only_new_groups() -> None:
    spec = replace(
        SPEC,
        landmarks=(
            SliceLandmark("lm_great_sphinx", ("Category:A",), "Great Sphinx of Giza", "synthetic"),
            SliceLandmark(LANDMARK, ("Category:Fort",), "Citadel of Qaitbay", "synthetic"),
        ),
    )
    records: list[dict[str, Any]] = []
    counter = 0

    def add(group: str, status: str, landmark_id: str | None, count: int) -> None:
        nonlocal counter
        for _ in range(count):
            counter += 1
            records.append(_minimal_record(f"img_{counter:016x}", group, status, landmark_id))

    for landmark_id in ("lm_great_sphinx", LANDMARK):
        for index in range(8):
            add(f"{landmark_id}-old{index}", "primary", landmark_id, 4)
    for index in range(6):
        add(f"near-old{index}", "distractor_near", None, 3)
    add("amb-old", "ambiguous", None, 3)
    first, _ = assign_splits(records, spec)
    old_split = {r["source_group_id"]: r["split"] for r in first if r["split"] != "unassigned"}
    assert old_split and "holdout" not in old_split.values()

    extended = [dict(r) for r in first]
    records = extended
    counter = 10_000
    for landmark_id in ("lm_great_sphinx", LANDMARK):
        for index in range(10):
            add(f"{landmark_id}-new{index}", "primary", landmark_id, 4)
    for index in range(10):
        add(f"near-new{index}", "distractor_near", None, 3)
    for index in range(5):
        add(f"amb-new{index}", "ambiguous", None, 2)
    frozen, frozen_images = frozen_assignment(first)
    second, report = assign_splits(records, spec, frozen=frozen, frozen_images=frozen_images, holdout=True)
    for record in first:
        if record["split"] != "unassigned":
            assert next(r for r in second if r["image_id"] == record["image_id"])["split"] == record["split"]

    new_split = {r["source_group_id"]: r["split"] for r in second if r["split"] != "unassigned"}
    for group, split in old_split.items():
        assert new_split[group] == split, group  # rule 7: no group moves
    assert report.frozen_groups == len(old_split)
    holdout_groups = {r["source_group_id"] for r in second if r["split"] == "holdout"}
    assert holdout_groups and all("new" in group for group in holdout_groups)
    assert {r["split"] for r in second if r["label_status"] == "distractor_near"} <= {
        "calib",
        "test",
        "holdout",
        "unassigned",
    }
    assert {r["split"] for r in second if r["label_status"] == "ambiguous"} <= {
        "test",
        "holdout",
        "unassigned",
    }
    by_group: dict[str, set[str]] = {}
    for r in second:
        if r["split"] != "unassigned":
            by_group.setdefault(r["source_group_id"], set()).add(r["split"])
    assert all(len(s) == 1 for s in by_group.values())


def test_unreachable_gate_b_groups_fall_back_and_are_reported() -> None:
    spec = replace(
        SPEC, landmarks=(SliceLandmark(LANDMARK, ("Category:Fort",), "Citadel of Qaitbay", "synthetic"),)
    )
    records = [_minimal_record(f"img_{i:016x}", f"g{i % 5}", "primary", LANDMARK) for i in range(1, 21)]
    _, report = assign_splits(records, spec, min_groups={Split.TEST: 3, Split.VAL: 2, Split.CALIB: 2})
    assert report.min_groups_unmet == [LANDMARK]


def test_ambiguous_sources_of_one_site_share_a_single_target(registry: LandmarkRegistry) -> None:
    spec = replace(
        SPEC,
        ambiguous=(
            AmbiguousSource("Category:Giza pyramid complex", "site_giza_necropolis", 5),
            AmbiguousSource("Category:Panoramics of Giza pyramid complex", "site_giza_necropolis", 3),
        ),
    )
    targets = [t for t in collection_targets(spec, registry) if t.key.startswith("ambiguous:")]
    assert len(targets) == 1
    assert targets[0].categories == (
        "Category:Giza pyramid complex",
        "Category:Panoramics of Giza pyramid complex",
    )
    assert targets[0].target == 8


def test_cross_split_near_duplicate_from_the_older_version_survives() -> None:
    spec = replace(
        SPEC, landmarks=(SliceLandmark(LANDMARK, ("Category:Fort",), "Citadel of Qaitbay", "synthetic"),)
    )
    records = [_minimal_record(f"img_{i:016x}", f"g{i % 6}", "primary", LANDMARK) for i in range(1, 25)]
    for record in records:
        record["phash"] = (
            "0" * 16 if record["image_id"].endswith("1") else None
        )  # only the twins carry a hash
    twins = [r for r in records if r["phash"] == "0" * 16]
    assert len(twins) >= 2
    twins[0]["dataset_version"], twins[0]["image_id"] = "0.2.0", "img_ffffffffffffff01"
    twins[1]["dataset_version"], twins[1]["image_id"] = "0.1.0", "img_ffffffffffffff11"
    twins[0]["source_group_id"], twins[1]["source_group_id"] = "new-group", "old-group"
    twins[0]["split"], twins[1]["split"] = "unassigned", "unassigned"
    old_id, new_id = twins[1]["image_id"], twins[0]["image_id"]
    # Both twins sit outside the gallery (pinned to different splits), so only the version tie-break decides.
    frozen = {"old-group": Split.TEST, "new-group": Split.CALIB}
    assigned, report = assign_splits(records, spec, frozen=frozen, frozen_images={old_id})
    survivors = {r["image_id"] for r in assigned if r.get("record_stage") == "admitted"}
    assert report.near_duplicates_excluded == 1
    assert old_id in survivors and new_id not in survivors
