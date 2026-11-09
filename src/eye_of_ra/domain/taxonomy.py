"""Landmark taxonomy (D-005): region -> physical site -> monument identity, with registry invariants.

The registry is loaded from ``data/landmarks.json`` by an adapter; this module holds the typed model and the
invariant checks that make the file trustworthy for downstream validation.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property
from typing import Final

from eye_of_ra.domain.errors import ValidationIssue

TIER_A_MIN_RAW_FILES: Final = 400
TIER_B_MIN_RAW_FILES: Final = 150
MULTI_IDENTITY_SITE_MIN: Final = 2


class SelectionStatus(StrEnum):
    SHORTLISTED = "shortlisted"
    SHORTLISTED_AT_RISK = "shortlisted_at_risk"
    RESERVE = "reserve"

    @property
    def is_recognition_target(self) -> bool:
        return self is not SelectionStatus.RESERVE


class AvailabilityTier(StrEnum):
    A = "A"
    B = "B"
    C = "C"

    @classmethod
    def for_raw_total(cls, raw_total: int) -> AvailabilityTier:
        if raw_total >= TIER_A_MIN_RAW_FILES:
            return cls.A
        if raw_total >= TIER_B_MIN_RAW_FILES:
            return cls.B
        return cls.C


class ValidationStatus(StrEnum):
    UNVALIDATED = "unvalidated"
    VALIDATED = "validated"


@dataclass(frozen=True, slots=True)
class Region:
    id: str
    name_en: str
    name_ar: str


@dataclass(frozen=True, slots=True)
class Site:
    id: str
    region_id: str
    name_en: str
    name_ar: str
    identity_count: int
    site_level_metrics: bool


@dataclass(frozen=True, slots=True)
class LicenseSample:
    n: int
    public_domain: int
    permissive: int
    reciprocal: int
    excluded: int
    unknown: int
    distinct_authors: int

    @property
    def classified_total(self) -> int:
        return self.public_domain + self.permissive + self.reciprocal + self.excluded + self.unknown


@dataclass(frozen=True, slots=True)
class CommonsEvidence:
    category: str
    resolution: str
    files_top: int
    subcats: int
    files_depth1: int
    raw_total: int
    tier: AvailabilityTier
    license_sample: LicenseSample
    note: str | None = None


@dataclass(frozen=True, slots=True)
class Landmark:
    id: str
    site_id: str
    region_id: str
    name_en: str
    name_ar: str
    aliases_en: tuple[str, ...]
    kind: str
    era: str
    confusable_group_id: str | None
    commons: CommonsEvidence
    distinctiveness_level: str
    distinctiveness_note: str
    selection_status: SelectionStatus
    selection_rationale: str
    validation_status: ValidationStatus
    validation_gate: str

    @property
    def is_recognition_target(self) -> bool:
        return self.selection_status.is_recognition_target


@dataclass(frozen=True, slots=True)
class ConfusableGroup:
    id: str
    members: tuple[str, ...]
    near_ood_commons_categories: tuple[str, ...]
    note: str


@dataclass(frozen=True, slots=True)
class SelectionSummary:
    candidates: int
    shortlisted: int
    shortlisted_at_risk: int
    reserve: int
    validated: int


@dataclass(frozen=True)
class LandmarkRegistry:
    """Immutable in-memory registry. ``validate`` returns every invariant violation instead of raising."""

    registry_version: str
    status: str
    generated: str
    regions: tuple[Region, ...]
    sites: tuple[Site, ...]
    confusable_groups: tuple[ConfusableGroup, ...]
    landmarks: tuple[Landmark, ...]
    selection_summary: SelectionSummary

    @cached_property
    def _regions_by_id(self) -> dict[str, Region]:
        return {region.id: region for region in self.regions}

    @cached_property
    def _sites_by_id(self) -> dict[str, Site]:
        return {site.id: site for site in self.sites}

    @cached_property
    def _landmarks_by_id(self) -> dict[str, Landmark]:
        return {landmark.id: landmark for landmark in self.landmarks}

    @cached_property
    def _groups_by_id(self) -> dict[str, ConfusableGroup]:
        return {group.id: group for group in self.confusable_groups}

    def region(self, region_id: str) -> Region | None:
        return self._regions_by_id.get(region_id)

    def site(self, site_id: str) -> Site | None:
        return self._sites_by_id.get(site_id)

    def landmark(self, landmark_id: str) -> Landmark | None:
        return self._landmarks_by_id.get(landmark_id)

    def confusable_group(self, group_id: str) -> ConfusableGroup | None:
        return self._groups_by_id.get(group_id)

    @property
    def recognition_targets(self) -> tuple[Landmark, ...]:
        return tuple(landmark for landmark in self.landmarks if landmark.is_recognition_target)

    @property
    def reserve_landmarks(self) -> tuple[Landmark, ...]:
        return tuple(landmark for landmark in self.landmarks if not landmark.is_recognition_target)

    @cached_property
    def near_ood_categories(self) -> frozenset[str]:
        """Commons categories admissible as ``distractor_category`` on near-OOD records (D-017, D-020)."""
        from_groups = {
            category for group in self.confusable_groups for category in group.near_ood_commons_categories
        }
        from_reserve = {landmark.commons.category for landmark in self.reserve_landmarks}
        return frozenset(from_groups | from_reserve)

    def validate(self) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        issues.extend(_check_unique_ids(self))
        issues.extend(_check_sites(self))
        issues.extend(_check_landmarks(self))
        issues.extend(_check_groups(self))
        issues.extend(_check_summary(self))
        return issues


def _check_unique_ids(registry: LandmarkRegistry) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    collections = {
        "regions": [region.id for region in registry.regions],
        "sites": [site.id for site in registry.sites],
        "confusable_groups": [group.id for group in registry.confusable_groups],
        "landmarks": [landmark.id for landmark in registry.landmarks],
    }
    for name, ids in collections.items():
        for duplicate, count in Counter(ids).items():
            if count > 1:
                issues.append(
                    ValidationIssue("REG-DUP-ID", f"id '{duplicate}' appears {count} times", location=name)
                )
    return issues


def _check_sites(registry: LandmarkRegistry) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    identity_counts = Counter(landmark.site_id for landmark in registry.landmarks)
    for site in registry.sites:
        location = f"sites[{site.id}]"
        if registry.region(site.region_id) is None:
            issues.append(
                ValidationIssue("REG-SITE-REGION", f"unknown region '{site.region_id}'", location=location)
            )
        actual = identity_counts.get(site.id, 0)
        if site.identity_count != actual:
            issues.append(
                ValidationIssue(
                    "REG-SITE-COUNT",
                    f"identity_count {site.identity_count} but {actual} landmark(s) reference the site",
                    location=location,
                )
            )
        expected_flag = actual >= MULTI_IDENTITY_SITE_MIN
        if site.site_level_metrics != expected_flag:
            issues.append(
                ValidationIssue(
                    "REG-SITE-METRICS-FLAG",
                    f"site_level_metrics must be {expected_flag} for {actual} identities (D-005)",
                    location=location,
                )
            )
    return issues


def _check_landmarks(registry: LandmarkRegistry) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for landmark in registry.landmarks:
        location = f"landmarks[{landmark.id}]"
        site = registry.site(landmark.site_id)
        if site is None:
            issues.append(
                ValidationIssue("REG-LM-SITE", f"unknown site '{landmark.site_id}'", location=location)
            )
        elif site.region_id != landmark.region_id:
            issues.append(
                ValidationIssue(
                    "REG-LM-REGION",
                    f"region '{landmark.region_id}' differs from site region '{site.region_id}'",
                    location=location,
                )
            )
        if (
            landmark.confusable_group_id is not None
            and registry.confusable_group(landmark.confusable_group_id) is None
        ):
            issues.append(
                ValidationIssue(
                    "REG-LM-GROUP",
                    f"unknown confusable group '{landmark.confusable_group_id}'",
                    location=location,
                )
            )
        issues.extend(_check_commons(landmark))
    return issues


def _check_commons(landmark: Landmark) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    commons = landmark.commons
    location = f"landmarks[{landmark.id}].commons"
    expected_total = commons.files_top + commons.files_depth1
    if commons.raw_total != expected_total:
        issues.append(
            ValidationIssue(
                "REG-LM-RAW-TOTAL", f"raw_total {commons.raw_total} != {expected_total}", location=location
            )
        )
    expected_tier = AvailabilityTier.for_raw_total(commons.raw_total)
    if commons.tier is not expected_tier:
        issues.append(
            ValidationIssue(
                "REG-LM-TIER",
                f"tier {commons.tier.value} but raw_total implies {expected_tier.value}",
                location=location,
            )
        )
    sample = commons.license_sample
    if sample.classified_total != sample.n:
        issues.append(
            ValidationIssue(
                "REG-LM-SAMPLE-SUM",
                f"license sample classes sum to {sample.classified_total} but n = {sample.n}",
                location=location,
            )
        )
    return issues


def _check_groups(registry: LandmarkRegistry) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for group in registry.confusable_groups:
        location = f"confusable_groups[{group.id}]"
        for member_id in group.members:
            member = registry.landmark(member_id)
            if member is None:
                issues.append(
                    ValidationIssue("REG-GROUP-MEMBER", f"unknown member '{member_id}'", location=location)
                )
            elif member.confusable_group_id != group.id:
                issues.append(
                    ValidationIssue(
                        "REG-GROUP-BACKLINK",
                        f"member '{member_id}' points to group '{member.confusable_group_id}'",
                        location=location,
                    )
                )
    return issues


def _check_summary(registry: LandmarkRegistry) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    summary = registry.selection_summary
    location = "selection_summary"
    if summary.candidates != len(registry.landmarks):
        issues.append(
            ValidationIssue(
                "REG-SUMMARY-CANDIDATES",
                f"candidates {summary.candidates} but {len(registry.landmarks)} landmarks",
                location=location,
            )
        )
    status_counts = Counter(landmark.selection_status for landmark in registry.landmarks)
    expected = {
        SelectionStatus.SHORTLISTED: summary.shortlisted,
        SelectionStatus.SHORTLISTED_AT_RISK: summary.shortlisted_at_risk,
        SelectionStatus.RESERVE: summary.reserve,
    }
    for status, declared in expected.items():
        actual = status_counts.get(status, 0)
        if declared != actual:
            issues.append(
                ValidationIssue(
                    "REG-SUMMARY-STATUS",
                    f"{status.value}: declared {declared}, actual {actual}",
                    location=location,
                )
            )
    validated = sum(
        1 for landmark in registry.landmarks if landmark.validation_status is ValidationStatus.VALIDATED
    )
    if summary.validated != validated:
        issues.append(
            ValidationIssue(
                "REG-SUMMARY-VALIDATED",
                f"validated: declared {summary.validated}, actual {validated}",
                location=location,
            )
        )
    return issues
