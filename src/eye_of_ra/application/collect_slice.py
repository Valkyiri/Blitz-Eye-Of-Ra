"""Use case: metadata-first collection of a slice (DATASET_PROTOCOL.md C1-C4).

List category files, classify licenses through the table, apply the protocol's admission filters, download
and store the admissible files one by one, and emit candidate plus admitted manifest records. Labels are
provisional (``probable``, ``unreviewed``) until the review step; nothing here can reach the gallery.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from eye_of_ra.domain.licensing import LicenseClass, LicenseDecision, LicenseTable
from eye_of_ra.domain.ports import FileSource, ImageDecoder, ImageSink
from eye_of_ra.domain.records import (
    ExclusionReason,
    LabelStatus,
    RecordStage,
    Source,
    Split,
    candidate_id_for,
)
from eye_of_ra.domain.slice import AmbiguousSource, SliceSpec
from eye_of_ra.domain.sources import SourceFile
from eye_of_ra.domain.taxonomy import LandmarkRegistry

_HISTORIC_TITLE = re.compile(r"\b(1[0-8]\d\d|19[0-4]\d)\b")
_DATE = re.compile(r"(\d{4})[-:/](\d{2})[-:/](\d{2})")
_NON_PHOTO_MIMES = frozenset({"image/svg+xml", "application/pdf", "image/gif", "image/vnd.djvu"})
_LISTING_FACTOR = 3
_MIN_LISTING = 30
LICENSE_REVIEW_REF = "D-018"


@dataclass
class CollectionStats:
    listed: int = 0
    admitted: Counter[str] = field(default_factory=Counter)
    excluded: Counter[str] = field(default_factory=Counter)
    download_failures: int = 0


@dataclass(frozen=True, slots=True)
class CollectionTarget:
    key: str
    categories: tuple[str, ...]
    target: int
    label_status: LabelStatus
    landmark_id: str | None = None
    site_id: str | None = None
    region_id: str | None = None
    distractor_category: str | None = None


def collection_targets(spec: SliceSpec, registry: LandmarkRegistry) -> list[CollectionTarget]:
    targets: list[CollectionTarget] = []
    for item in spec.landmarks:
        landmark = registry.landmark(item.landmark_id)
        if landmark is None or not landmark.is_recognition_target:
            raise ValueError(f"slice landmark {item.landmark_id} is not a shortlisted registry identity")
        targets.append(
            CollectionTarget(
                key=item.landmark_id,
                categories=item.commons_categories,
                target=item.target or spec.per_identity_target,
                label_status=LabelStatus.PRIMARY,
                landmark_id=landmark.id,
                site_id=landmark.site_id,
                region_id=landmark.region_id,
            )
        )
    for distractor in spec.distractors:
        if (
            distractor.label_status is LabelStatus.DISTRACTOR_NEAR
            and distractor.category not in registry.near_ood_categories
        ):
            raise ValueError(f"near-OOD category {distractor.category} is not registered in the registry")
        targets.append(
            CollectionTarget(
                key=distractor.category,
                categories=(distractor.category,),
                target=distractor.target,
                label_status=distractor.label_status,
                distractor_category=distractor.category,
            )
        )
    by_site: dict[str, list[AmbiguousSource]] = {}
    for ambiguous in spec.ambiguous:
        by_site.setdefault(ambiguous.site_id, []).append(ambiguous)
    for site_id, sources in by_site.items():
        site = registry.site(site_id)
        if site is None:
            raise ValueError(f"ambiguous source site {site_id} is not in the registry")
        # Ambiguous records carry the site, not the category, so all categories of one site share one target
        # (their targets add up) and are listed in order until it is met.
        targets.append(
            CollectionTarget(
                key=f"ambiguous:{site_id}",
                categories=tuple(source.category for source in sources),
                target=sum(source.target for source in sources),
                label_status=LabelStatus.AMBIGUOUS,
                site_id=site.id,
                region_id=site.region_id,
            )
        )
    return targets


def collect_slice(
    spec: SliceSpec,
    registry: LandmarkRegistry,
    source: FileSource,
    decoder: ImageDecoder,
    sink: ImageSink,
    table: LicenseTable,
    *,
    allowed_mimes: tuple[str, ...],
    labeler: str,
    today: str,
    existing: Sequence[Mapping[str, Any]] = (),
    log: Callable[[str], None] = lambda _message: None,
) -> tuple[list[dict[str, Any]], CollectionStats]:
    """Collect up to each target. ``existing`` records (an earlier run of the same slice) are never re-fetched
    and count toward their target, so a run with a raised target or added categories only appends."""
    records: list[dict[str, Any]] = []
    stats = CollectionStats()
    seen_titles = {str(record["source_item_id"]) for record in existing}
    seen_sha1 = {_sha1_from_notes(record) for record in existing}
    admitted_ids = {str(record["image_id"]) for record in existing if record.get("image_id")}
    already = _admitted_counts(existing)
    for target in collection_targets(spec, registry):
        collected = already.get(target.key, 0)
        for category in target.categories:
            if collected >= target.target:
                break
            listing = source.list_category_files(category, max(target.target * _LISTING_FACTOR, _MIN_LISTING))
            for file in listing:
                if collected >= target.target:
                    break
                if file.title in seen_titles:
                    continue
                seen_titles.add(file.title)
                stats.listed += 1
                decision = table.classify(file.license_raw)
                candidate = _candidate_record(file, decision, spec)
                reason = _exclusion_reason(file, decision, spec, allowed_mimes, seen_sha1)
                if reason is not None:
                    records.append(_excluded(candidate, reason, None))
                    stats.excluded[reason.value] += 1
                    continue
                seen_sha1.add(file.sha1)
                try:
                    decoded, _mime = decoder.decode(source.download(file.download_url))
                    stored = sink.save(decoded)
                except Exception as exc:  # any source or decode failure is recorded, never fatal
                    records.append(
                        _excluded(
                            candidate, ExclusionReason.OUT_OF_SCOPE, f"download or decode failed: {exc}"
                        )
                    )
                    stats.download_failures += 1
                    continue
                if stored.image_id in admitted_ids:
                    records.append(_excluded(candidate, ExclusionReason.DUPLICATE, "identical stored bytes"))
                    stats.excluded[ExclusionReason.DUPLICATE.value] += 1
                    continue
                admitted_ids.add(stored.image_id)
                records.append(candidate)
                records.append(_admitted_record(candidate, stored, file, target, spec, labeler, today))
                collected += 1
                stats.admitted[target.key] += 1
        log(f"{target.key}: {collected}/{target.target} admitted")
    return records, stats


def _admitted_counts(existing: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Admitted (or reviewed-and-excluded) images already collected per target key, so append runs top up."""
    counts: Counter[str] = Counter()
    for record in existing:
        if not record.get("sha256"):
            continue  # metadata-only candidates were never downloaded
        status = str(record.get("label_status"))
        if record.get("landmark_id"):
            counts[str(record["landmark_id"])] += 1
        elif record.get("distractor_category"):
            counts[str(record["distractor_category"])] += 1
        elif status == LabelStatus.AMBIGUOUS.value or record.get("site_id"):
            counts[f"ambiguous:{record.get('site_id')}"] += 1
    return dict(counts)


def _sha1_from_notes(record: Mapping[str, Any]) -> str:
    match = re.search(r"commons sha1 ([0-9a-f]+)", str(record.get("notes") or ""))
    return match.group(1) if match else ""


def _exclusion_reason(
    file: SourceFile,
    decision: LicenseDecision,
    spec: SliceSpec,
    allowed_mimes: tuple[str, ...],
    seen_sha1: set[str],
) -> ExclusionReason | None:
    if decision.license_class is LicenseClass.UNKNOWN:
        return ExclusionReason.LICENSE_UNVERIFIED
    if not decision.admissible:
        return ExclusionReason.LICENSE_EXCLUDED
    if file.mime in _NON_PHOTO_MIMES:
        return ExclusionReason.NOT_PHOTOGRAPH
    if file.mime not in allowed_mimes:
        return ExclusionReason.OUT_OF_SCOPE
    lowered = file.title.lower()
    if any(keyword in lowered for keyword in spec.title_exclusions):
        return ExclusionReason.NOT_PHOTOGRAPH
    year = _year(file.date_original)
    title_year = _HISTORIC_TITLE.search(file.title)
    if (year is not None and year < spec.min_year) or (
        title_year and int(title_year.group(1)) < spec.min_year
    ):
        return ExclusionReason.HISTORIC_PRE_1950
    if min(file.width, file.height) < spec.min_side_px:
        return ExclusionReason.LOW_RESOLUTION
    if file.sha1 in seen_sha1:
        return ExclusionReason.DUPLICATE
    return None


def _year(date_text: str | None) -> int | None:
    match = _DATE.search(date_text or "")
    return int(match.group(1)) if match else None


def _iso_date(date_text: str | None) -> str | None:
    """A real calendar date or None; Commons often carries year-only values such as ``1890-00-00``."""
    match = _DATE.search(date_text or "")
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
    except ValueError:
        return None


def group_id_for(file: SourceFile) -> str:
    author = " ".join((file.artist or file.uploader).lower().split())
    return f"{Source.WIKIMEDIA_COMMONS.value}:{author or 'unknown'}"


def _license_url(decision: LicenseDecision, file: SourceFile) -> str | None:
    if file.license_url:
        return file.license_url
    if decision.license and decision.license.startswith("CC-BY"):
        kind = "by-sa" if "-SA-" in decision.license else "by"
        return f"https://creativecommons.org/licenses/{kind}/{decision.license.rsplit('-', 1)[1]}/"
    return None


def _candidate_record(file: SourceFile, decision: LicenseDecision, spec: SliceSpec) -> dict[str, Any]:
    group = group_id_for(file)
    capture_date = _iso_date(file.date_original)
    upload_date = file.upload_timestamp[:10] or None
    author = file.artist or file.uploader
    title = file.title.removeprefix("File:")
    record: dict[str, Any] = {
        "candidate_id": candidate_id_for(Source.WIKIMEDIA_COMMONS, file.title),
        "record_stage": RecordStage.CANDIDATE.value,
        "dataset_version": spec.dataset_version,
        "label_status": LabelStatus.UNLABELLED.value,
        "source": Source.WIKIMEDIA_COMMONS.value,
        "source_item_id": file.title,
        "source_url": file.page_url,
        "source_group_id": group,
        "session_id": f"{group}:{capture_date or upload_date or 'undated'}",
        "author": author,
        "captured_at": capture_date,
        "uploaded_at": upload_date,
        "license_raw": file.license_raw,
        "license": decision.license,
        "license_class": decision.license_class.value,
        "license_url": _license_url(decision, file),
        "attribution_text": (
            f"{author}, {title}, Wikimedia Commons, {file.license_raw}"
            if decision.license_class in {LicenseClass.PERMISSIVE, LicenseClass.RECIPROCAL}
            else None
        ),
        "obligations": sorted(obligation.value for obligation in decision.obligations),
        "split": Split.UNASSIGNED.value,
        "review_status": "unreviewed",
        "notes": f"commons sha1 {file.sha1}; original {file.width}x{file.height} {file.mime}",
    }
    return record


def _excluded(candidate: dict[str, Any], reason: ExclusionReason, note: str | None) -> dict[str, Any]:
    record = dict(candidate)
    record["label_status"] = LabelStatus.EXCLUDED.value
    record["exclusion_reason"] = reason.value
    if note:
        record["notes"] = f"{record['notes']}; {note}"[:500]
    return record


def _admitted_record(
    candidate: dict[str, Any],
    stored: Any,
    file: SourceFile,
    target: CollectionTarget,
    spec: SliceSpec,
    labeler: str,
    today: str,
) -> dict[str, Any]:
    record = dict(candidate)
    record.update(
        {
            "image_id": stored.image_id,
            "record_stage": RecordStage.ADMITTED.value,
            "label_status": target.label_status.value,
            "landmark_id": target.landmark_id,
            "site_id": target.site_id,
            "region_id": target.region_id,
            "distractor_category": target.distractor_category,
            "view_type": "unknown",
            "conditions": [],
            "sha256": stored.sha256,
            "phash": stored.phash,
            "width": stored.width,
            "height": stored.height,
            "mime": stored.mime,
            "split": Split.UNASSIGNED.value,
            "split_version": spec.split_version,
            "labeler": labeler,
            "labeled_at": today,
            "review_status": "unreviewed",
            "notes": f"{candidate['notes']}; stored from {file.download_url.rsplit('/', 1)[-1][:80]}"[:500],
        }
    )
    if target.label_status is LabelStatus.PRIMARY:
        record["label_confidence"] = "probable"
    if record["license_class"] == LicenseClass.RECIPROCAL.value:
        record["license_review_ref"] = LICENSE_REVIEW_REF
    return record
