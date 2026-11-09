"""Registry invariants on a small SYNTHETIC registry, plus tier boundaries."""

from __future__ import annotations

from dataclasses import replace

import pytest

from eye_of_ra.domain.taxonomy import (
    AvailabilityTier,
    CommonsEvidence,
    ConfusableGroup,
    Landmark,
    LandmarkRegistry,
    LicenseSample,
    Region,
    SelectionStatus,
    SelectionSummary,
    Site,
    ValidationStatus,
)


def _landmark(
    landmark_id: str,
    site_id: str,
    region_id: str,
    *,
    group: str | None = None,
    status: SelectionStatus = SelectionStatus.SHORTLISTED,
    raw_total: int = 500,
    category: str | None = None,
) -> Landmark:
    files_top = raw_total // 2
    return Landmark(
        id=landmark_id,
        site_id=site_id,
        region_id=region_id,
        name_en=landmark_id,
        name_ar="اختبار",
        aliases_en=(),
        kind="temple",
        era="synthetic",
        confusable_group_id=group,
        commons=CommonsEvidence(
            category=category or f"Category:{landmark_id}",
            resolution="guess",
            files_top=files_top,
            subcats=1,
            files_depth1=raw_total - files_top,
            raw_total=raw_total,
            tier=AvailabilityTier.for_raw_total(raw_total),
            license_sample=LicenseSample(50, 10, 10, 30, 0, 0, 20),
        ),
        distinctiveness_level="high",
        distinctiveness_note="synthetic",
        selection_status=status,
        selection_rationale="synthetic",
        validation_status=ValidationStatus.UNVALIDATED,
        validation_gate="Gate B",
    )


def make_registry() -> LandmarkRegistry:
    """Two regions, three sites, four landmarks (one reserve), one confusable group. All invariants hold."""
    return LandmarkRegistry(
        registry_version="test",
        status="synthetic",
        generated="2026-01-01",
        regions=(Region("reg_a", "A", "أ"), Region("reg_b", "B", "ب")),
        sites=(
            Site("site_x", "reg_a", "X", "س", identity_count=2, site_level_metrics=True),
            Site("site_y", "reg_a", "Y", "ص", identity_count=1, site_level_metrics=False),
            Site("site_z", "reg_b", "Z", "ز", identity_count=1, site_level_metrics=False),
        ),
        confusable_groups=(
            ConfusableGroup("cg_pair", ("lm_one", "lm_two"), ("Category:Lookalike",), "synthetic"),
        ),
        landmarks=(
            _landmark("lm_one", "site_x", "reg_a", group="cg_pair"),
            _landmark("lm_two", "site_x", "reg_a", group="cg_pair"),
            _landmark("lm_three", "site_y", "reg_a", raw_total=200),
            _landmark("lm_reserve", "site_z", "reg_b", status=SelectionStatus.RESERVE, raw_total=100),
        ),
        selection_summary=SelectionSummary(
            candidates=4, shortlisted=3, shortlisted_at_risk=0, reserve=1, validated=0
        ),
    )


def codes(registry: LandmarkRegistry) -> list[str]:
    return sorted(issue.code for issue in registry.validate())


def test_consistent_registry_has_no_issues() -> None:
    assert make_registry().validate() == []


def test_lookups_and_targets() -> None:
    registry = make_registry()
    assert registry.landmark("lm_one") is not None
    assert registry.landmark("lm_missing") is None
    assert {landmark.id for landmark in registry.recognition_targets} == {"lm_one", "lm_two", "lm_three"}
    assert [landmark.id for landmark in registry.reserve_landmarks] == ["lm_reserve"]
    assert registry.near_ood_categories == frozenset({"Category:Lookalike", "Category:lm_reserve"})


@pytest.mark.parametrize(
    ("raw_total", "tier"),
    [
        (0, AvailabilityTier.C),
        (149, AvailabilityTier.C),
        (150, AvailabilityTier.B),
        (399, AvailabilityTier.B),
        (400, AvailabilityTier.A),
    ],
)
def test_tier_boundaries(raw_total: int, tier: AvailabilityTier) -> None:
    assert AvailabilityTier.for_raw_total(raw_total) is tier


def test_duplicate_ids_are_reported() -> None:
    base = make_registry()
    registry = replace(base, regions=(*base.regions, Region("reg_a", "dup", "dup")))
    assert "REG-DUP-ID" in codes(registry)


def test_site_with_unknown_region_and_wrong_counts() -> None:
    base = make_registry()
    sites = list(base.sites)
    sites[1] = replace(sites[1], region_id="reg_missing", identity_count=5, site_level_metrics=True)
    registry = replace(base, sites=tuple(sites))
    # lm_three sits on site_y, so the site's bogus region also surfaces as a landmark/site region mismatch
    assert codes(registry) == ["REG-LM-REGION", "REG-SITE-COUNT", "REG-SITE-METRICS-FLAG", "REG-SITE-REGION"]


def test_landmark_links_and_commons_arithmetic() -> None:
    base = make_registry()
    landmarks = list(base.landmarks)
    broken = replace(
        landmarks[2],
        site_id="site_missing",
        confusable_group_id="cg_missing",
        commons=replace(landmarks[2].commons, raw_total=999, tier=AvailabilityTier.C),
    )
    landmarks[2] = broken
    registry = replace(base, landmarks=tuple(landmarks))
    found = codes(registry)
    for code in ("REG-LM-SITE", "REG-LM-GROUP", "REG-LM-RAW-TOTAL", "REG-LM-TIER"):
        assert code in found
    assert "REG-SITE-COUNT" in found  # site_y lost its only identity


def test_region_mismatch_between_landmark_and_site() -> None:
    base = make_registry()
    landmarks = list(base.landmarks)
    landmarks[0] = replace(landmarks[0], region_id="reg_b")
    assert "REG-LM-REGION" in codes(replace(base, landmarks=tuple(landmarks)))


def test_license_sample_must_sum_to_n() -> None:
    base = make_registry()
    landmarks = list(base.landmarks)
    sample = replace(landmarks[0].commons.license_sample, unknown=7)
    landmarks[0] = replace(landmarks[0], commons=replace(landmarks[0].commons, license_sample=sample))
    assert "REG-LM-SAMPLE-SUM" in codes(replace(base, landmarks=tuple(landmarks)))


def test_group_membership_must_be_bidirectional() -> None:
    base = make_registry()
    registry = replace(
        base, confusable_groups=(ConfusableGroup("cg_pair", ("lm_one", "lm_three", "lm_ghost"), (), "x"),)
    )
    found = codes(registry)
    assert "REG-GROUP-MEMBER" in found
    assert "REG-GROUP-BACKLINK" in found


def test_summary_counts_are_checked() -> None:
    base = make_registry()
    summary = SelectionSummary(candidates=3, shortlisted=2, shortlisted_at_risk=1, reserve=1, validated=1)
    found = codes(replace(base, selection_summary=summary))
    assert found.count("REG-SUMMARY-STATUS") == 2
    assert "REG-SUMMARY-CANDIDATES" in found
    assert "REG-SUMMARY-VALIDATED" in found
