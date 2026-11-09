"""Registry-aware manifest checks: the second validation layer (DATASET_PROTOCOL.md §9, schema
``x-registry-validation``). Operates on schema-valid records only. Every finding is an error unless stated,
and the validator fails closed: unknown licenses, hand-set classes and inconsistent metadata are rejected.

Issue codes: MAN-CANDIDATE-ID, MAN-IMAGE-ID, MAN-LICENSE-CLASS, MAN-LICENSE-ID, MAN-OBLIGATIONS,
MAN-LANDMARK-UNKNOWN, MAN-LANDMARK-RESERVE, MAN-SITE-UNKNOWN, MAN-SITE-MISMATCH, MAN-REGION-MISMATCH,
MAN-DISTRACTOR-CATEGORY, MAN-CANDIDATE-MISSING, MAN-CANDIDATE-MISMATCH, MAN-CANDIDATE-EXCLUDED,
MAN-DUP-CANDIDATE, MAN-DUP-IMAGE-ID, MAN-DUP-SHA256, MAN-GROUP-LEAK, MAN-SESSION-LEAK,
MAN-MIXED-VERSIONS (warning).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from eye_of_ra.domain.errors import Severity, ValidationIssue
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.records import LabelStatus, ManifestRecord, Split, candidate_id_for, image_id_for
from eye_of_ra.domain.taxonomy import Landmark, LandmarkRegistry


@dataclass(frozen=True, slots=True)
class LocatedRecord:
    location: str
    record: ManifestRecord


def check_records(
    records: Sequence[LocatedRecord], registry: LandmarkRegistry, table: LicenseTable
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for located in records:
        issues.extend(_check_ids(located))
        issues.extend(_check_license(located, table))
        issues.extend(_check_registry_links(located, registry))
    issues.extend(_check_candidates_for_admitted(records))
    issues.extend(_check_uniqueness(records))
    issues.extend(_check_split_leakage(records))
    issues.extend(_check_versions(records))
    return issues


def _check_ids(located: LocatedRecord) -> list[ValidationIssue]:
    record, location = located.record, located.location
    issues: list[ValidationIssue] = []
    expected_candidate = candidate_id_for(record.source, record.source_item_id)
    if record.candidate_id != expected_candidate:
        issues.append(
            ValidationIssue(
                "MAN-CANDIDATE-ID",
                f"candidate_id does not derive from source and item id (expected {expected_candidate})",
                location=location,
            )
        )
    if record.is_admitted and record.sha256 is not None and record.image_id != image_id_for(record.sha256):
        issues.append(
            ValidationIssue(
                "MAN-IMAGE-ID",
                f"image_id does not match the sha256 prefix (expected {image_id_for(record.sha256)})",
                location=location,
            )
        )
    return issues


def _check_license(located: LocatedRecord, table: LicenseTable) -> list[ValidationIssue]:
    record, location = located.record, located.location
    decision = table.classify(record.license_raw)
    issues: list[ValidationIssue] = []
    if decision.license_class is not record.license_class:
        issues.append(
            ValidationIssue(
                "MAN-LICENSE-CLASS",
                f"license_class {record.license_class.value} but table {table.VERSION} classifies "
                f"'{record.license_raw}' as {decision.license_class.value}",
                location=location,
            )
        )
    if decision.license != record.license:
        issues.append(
            ValidationIssue(
                "MAN-LICENSE-ID",
                f"license {record.license!r} but license table {table.VERSION} derives {decision.license!r}",
                location=location,
            )
        )
    missing = decision.obligations - record.obligations
    if missing:
        names = ", ".join(sorted(obligation.value for obligation in missing))
        issues.append(
            ValidationIssue("MAN-OBLIGATIONS", f"obligations missing from record: {names}", location=location)
        )
    return issues


def _check_registry_links(located: LocatedRecord, registry: LandmarkRegistry) -> list[ValidationIssue]:
    record, location = located.record, located.location
    issues: list[ValidationIssue] = []
    landmark: Landmark | None = None
    if record.landmark_id is not None:
        landmark = registry.landmark(record.landmark_id)
        if landmark is None:
            issues.append(
                ValidationIssue(
                    "MAN-LANDMARK-UNKNOWN",
                    f"landmark '{record.landmark_id}' is not in the registry",
                    location=location,
                )
            )
        elif not landmark.is_recognition_target:
            issues.append(
                ValidationIssue(
                    "MAN-LANDMARK-RESERVE",
                    f"landmark '{record.landmark_id}' is a reserve identity "
                    "(allowed only as distractor_category)",
                    location=location,
                )
            )
    if record.label_status is LabelStatus.PRIMARY and landmark is not None:
        if landmark.site_id != record.site_id:
            issues.append(
                ValidationIssue(
                    "MAN-SITE-MISMATCH",
                    f"site_id {record.site_id} but registry places {landmark.id} at {landmark.site_id}",
                    location=location,
                )
            )
        if landmark.region_id != record.region_id:
            issues.append(
                ValidationIssue(
                    "MAN-REGION-MISMATCH",
                    f"region_id {record.region_id} but registry places {landmark.id} in {landmark.region_id}",
                    location=location,
                )
            )
    if record.label_status is LabelStatus.AMBIGUOUS:
        issues.extend(_check_ambiguous(located, registry, landmark))
    is_near_distractor = record.label_status is LabelStatus.DISTRACTOR_NEAR
    if is_near_distractor and record.distractor_category not in registry.near_ood_categories:
        issues.append(
            ValidationIssue(
                "MAN-DISTRACTOR-CATEGORY",
                f"distractor_category {record.distractor_category!r} is neither a registry near-OOD category "
                "nor a reserve identity's Commons category",
                location=location,
            )
        )
    return issues


def _check_ambiguous(
    located: LocatedRecord, registry: LandmarkRegistry, landmark: Landmark | None
) -> list[ValidationIssue]:
    record, location = located.record, located.location
    issues: list[ValidationIssue] = []
    site = registry.site(record.site_id) if record.site_id is not None else None
    if site is None:
        issues.append(
            ValidationIssue(
                "MAN-SITE-UNKNOWN", f"site '{record.site_id}' is not in the registry", location=location
            )
        )
        return issues
    if record.region_id is not None and record.region_id != site.region_id:
        issues.append(
            ValidationIssue(
                "MAN-REGION-MISMATCH",
                f"region_id {record.region_id} but site {site.id} is in {site.region_id}",
                location=location,
            )
        )
    if landmark is not None and landmark.site_id != site.id:
        issues.append(
            ValidationIssue(
                "MAN-SITE-MISMATCH",
                f"landmark {record.landmark_id} is not at site {site.id}",
                location=location,
            )
        )
    return issues


def _check_candidates_for_admitted(records: Sequence[LocatedRecord]) -> list[ValidationIssue]:
    candidates = {
        (located.record.dataset_version, located.record.candidate_id): located.record
        for located in records
        if located.record.is_candidate
    }
    issues: list[ValidationIssue] = []
    for located in records:
        record = located.record
        if not record.is_admitted:
            continue
        candidate = candidates.get((record.dataset_version, record.candidate_id))
        if candidate is None:
            issues.append(
                ValidationIssue(
                    "MAN-CANDIDATE-MISSING",
                    f"no candidate record {record.candidate_id} in dataset version {record.dataset_version}",
                    location=located.location,
                )
            )
            continue
        if candidate.label_status is LabelStatus.EXCLUDED:
            issues.append(
                ValidationIssue(
                    "MAN-CANDIDATE-EXCLUDED",
                    f"excluded candidate ({candidate.exclusion_reason}) cannot be admitted",
                    location=located.location,
                )
            )
        differing = [
            name
            for name in ("source", "source_item_id", "license_raw")
            if getattr(candidate, name) != getattr(record, name)
        ]
        if differing:
            issues.append(
                ValidationIssue(
                    "MAN-CANDIDATE-MISMATCH",
                    f"admitted record differs from its candidate in: {', '.join(differing)}",
                    location=located.location,
                )
            )
    return issues


def _check_uniqueness(records: Sequence[LocatedRecord]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    seen_candidates: dict[tuple[str, str], str] = {}
    seen_images: dict[str, str] = {}
    seen_hashes: dict[str, str] = {}
    for located in records:
        record = located.record
        if record.is_candidate:
            key = (record.dataset_version, record.candidate_id)
            if key in seen_candidates:
                issues.append(
                    ValidationIssue(
                        "MAN-DUP-CANDIDATE",
                        f"candidate {record.candidate_id} already defined at {seen_candidates[key]}",
                        location=located.location,
                    )
                )
            seen_candidates.setdefault(key, located.location)
            continue
        if record.image_id is not None:
            if record.image_id in seen_images:
                issues.append(
                    ValidationIssue(
                        "MAN-DUP-IMAGE-ID",
                        f"image_id {record.image_id} already defined at {seen_images[record.image_id]}",
                        location=located.location,
                    )
                )
            seen_images.setdefault(record.image_id, located.location)
        if record.sha256 is not None:
            if record.sha256 in seen_hashes:
                issues.append(
                    ValidationIssue(
                        "MAN-DUP-SHA256",
                        f"exact duplicate of {seen_hashes[record.sha256]} (same sha256)",
                        location=located.location,
                    )
                )
            seen_hashes.setdefault(record.sha256, located.location)
    return issues


def _check_split_leakage(records: Sequence[LocatedRecord]) -> list[ValidationIssue]:
    group_splits: dict[str, dict[Split, list[str]]] = defaultdict(lambda: defaultdict(list))
    session_splits: dict[str, dict[Split, list[str]]] = defaultdict(lambda: defaultdict(list))
    for located in records:
        record = located.record
        if record.split is Split.UNASSIGNED:
            continue
        group_splits[record.source_group_id][record.split].append(located.location)
        if record.session_id is not None:
            session_splits[record.session_id][record.split].append(located.location)
    issues: list[ValidationIssue] = []
    issues.extend(_leaks("MAN-GROUP-LEAK", "source group", group_splits))
    issues.extend(_leaks("MAN-SESSION-LEAK", "session", session_splits))
    return issues


def _leaks(code: str, unit: str, by_key: dict[str, dict[Split, list[str]]]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for key, splits in sorted(by_key.items()):
        if len(splits) <= 1:
            continue
        detail = "; ".join(
            f"{split.value}: {', '.join(locations)}" for split, locations in sorted(splits.items())
        )
        issues.append(
            ValidationIssue(code, f"{unit} '{key}' appears in several splits ({detail})", location=key)
        )
    return issues


def _check_versions(records: Sequence[LocatedRecord]) -> list[ValidationIssue]:
    versions = sorted({located.record.dataset_version for located in records})
    if len(versions) > 1:
        return [
            ValidationIssue(
                "MAN-MIXED-VERSIONS",
                f"manifest mixes dataset versions {', '.join(versions)}",
                severity=Severity.WARNING,
            )
        ]
    return []
