"""Use case: deduplicate reviewed records and assign source-grouped splits (DATASET_PROTOCOL.md §4-§5)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.records import ExclusionReason, LabelStatus, RecordStage, Split
from eye_of_ra.domain.slice import SliceSpec
from eye_of_ra.domain.splits import (
    DEFAULT_SHARES,
    DISTRACTOR_SHARES,
    GALLERY_GROUP_CAP,
    SplitItem,
    assign_distractor_splits,
    assign_identity_splits,
)

DEFAULT_MIN_GROUPS: Mapping[Split, int] = {Split.TEST: 2, Split.VAL: 1, Split.CALIB: 1}
GATE_B_MIN_GROUPS: Mapping[Split, int] = {Split.TEST: 3, Split.VAL: 2, Split.CALIB: 2}
"""Protocol §4 rule 3 (Gate B): distinct groups per identity."""
M4_MINIMUM_IMAGES: Mapping[Split, int] = {Split.GALLERY: 20, Split.VAL: 5, Split.CALIB: 5, Split.TEST: 10}
GATE_B_MINIMUM_IMAGES: Mapping[Split, int] = {
    Split.GALLERY: 40,
    Split.VAL: 10,
    Split.CALIB: 10,
    Split.TEST: 20,
}
IDENTITY_SHARES_WITH_HOLDOUT: Mapping[Split, float] = {
    Split.GALLERY: 0.45,
    Split.VAL: 0.15,
    Split.CALIB: 0.15,
    Split.TEST: 0.15,
    Split.HOLDOUT: 0.10,
}
DISTRACTOR_SHARES_WITH_HOLDOUT: Mapping[Split, float] = {
    Split.CALIB: 0.45,
    Split.TEST: 0.40,
    Split.HOLDOUT: 0.15,
}
AMBIGUOUS_SHARES: Mapping[Split, float] = {Split.TEST: 1.0}
AMBIGUOUS_SHARES_WITH_HOLDOUT: Mapping[Split, float] = {Split.TEST: 0.8, Split.HOLDOUT: 0.2}
NEAR_DUPLICATE_HAMMING = 8
SPLIT_RESTARTS = 32


@dataclass
class SplitReport:
    per_landmark: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    groups_per_landmark: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    distractors: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    ambiguous: Counter[str] = field(default_factory=Counter)
    shortfalls: dict[str, dict[str, int]] = field(default_factory=dict)
    min_groups_unmet: list[str] = field(default_factory=list)
    frozen_groups: int = 0
    gallery_cap_violations: list[dict[str, Any]] = field(default_factory=list)
    exact_duplicates_excluded: int = 0
    near_duplicates_excluded: int = 0
    unreviewed_left_unassigned: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "per_landmark": {key: dict(value) for key, value in self.per_landmark.items()},
            "groups_per_landmark": {key: dict(value) for key, value in self.groups_per_landmark.items()},
            "distractors": {key: dict(value) for key, value in self.distractors.items()},
            "ambiguous": dict(self.ambiguous),
            "shortfalls": self.shortfalls,
            "min_groups_unmet": self.min_groups_unmet,
            "frozen_groups": self.frozen_groups,
            "gallery_cap_violations": self.gallery_cap_violations,
            "exact_duplicates_excluded": self.exact_duplicates_excluded,
            "near_duplicates_excluded": self.near_duplicates_excluded,
            "unreviewed_left_unassigned": self.unreviewed_left_unassigned,
        }


def _hamming(hash_a: str, hash_b: str) -> int:
    return bin(int(hash_a, 16) ^ int(hash_b, 16)).count("1")


def _is_reviewed_admitted(record: Mapping[str, Any]) -> bool:
    if record.get("record_stage") != RecordStage.ADMITTED.value or record.get("review_status") != "reviewed":
        return False
    if record.get("label_status") == LabelStatus.PRIMARY.value:
        return record.get("label_confidence") == "certain"
    return True


def _demote(record: dict[str, Any], reason: ExclusionReason) -> None:
    record["record_stage"] = RecordStage.CANDIDATE.value
    record["label_status"] = LabelStatus.EXCLUDED.value
    record["exclusion_reason"] = reason.value
    record["split"] = Split.UNASSIGNED.value
    for key in ("image_id", "split_version", "label_confidence"):
        record.pop(key, None)


def assign_splits(
    records: list[dict[str, Any]],
    spec: SliceSpec,
    min_groups: Mapping[Split, int] = DEFAULT_MIN_GROUPS,
    hamming_threshold: int = NEAR_DUPLICATE_HAMMING,
    minimum_images: Mapping[Split, int] = M4_MINIMUM_IMAGES,
    *,
    frozen: Mapping[str, Split] | None = None,
    frozen_images: Collection[str] = (),
    holdout: bool = False,
) -> tuple[list[dict[str, Any]], SplitReport]:
    """Identities are assigned most-constrained first (fewest distinct groups, then spec order); a
    photographer group keeps the split of its first placement across identities, distractors and the
    ambiguous subset, so §5.3 holds for the whole manifest. Each placement keeps the best of
    ``SPLIT_RESTARTS`` seeded shuffles against ``minimum_images``.

    ``frozen`` pins the groups the previous dataset version placed (protocol §4 rule 7: a new version never
    moves a group) and ``frozen_images`` keeps those images ahead of new ones under the gallery cap;
    ``holdout`` routes a share of the newly placed groups into the reserved ``holdout`` split.
    When an identity cannot reach ``min_groups`` even after repair, it falls back to the
    Milestone 4 minimums and is listed in ``min_groups_unmet`` instead of aborting the run."""
    report = SplitReport()
    eligible = [record for record in records if _is_reviewed_admitted(record)]
    twins_to_drop: set[str] = set()

    seen_hashes: dict[str, str] = {}
    survivors: list[dict[str, Any]] = []
    for record in eligible:
        digest = record["sha256"]
        if digest in seen_hashes:
            _demote(record, ExclusionReason.DUPLICATE)
            twins_to_drop.add(record["candidate_id"])
            report.exact_duplicates_excluded += 1
            continue
        seen_hashes[digest] = record["image_id"]
        survivors.append(record)

    assignment: dict[str, Split] = {}
    pinned: dict[str, Split] = {}
    group_of = {record["image_id"]: record["source_group_id"] for record in survivors}
    if frozen:
        pinned.update({group: split for group, split in frozen.items() if split is not Split.UNASSIGNED})
        report.frozen_groups = len(pinned)
    identity_shares = IDENTITY_SHARES_WITH_HOLDOUT if holdout else DEFAULT_SHARES
    distractor_shares = DISTRACTOR_SHARES_WITH_HOLDOUT if holdout else DISTRACTOR_SHARES
    ambiguous_shares = AMBIGUOUS_SHARES_WITH_HOLDOUT if holdout else AMBIGUOUS_SHARES

    def place(part: Mapping[str, Split]) -> None:
        assignment.update(part)
        for key, split in part.items():
            if split is not Split.UNASSIGNED:
                pinned.setdefault(group_of[key], split)

    items_by_landmark = {
        landmark_id: [
            SplitItem(record["image_id"], record["source_group_id"])
            for record in survivors
            if record["label_status"] == LabelStatus.PRIMARY.value and record["landmark_id"] == landmark_id
        ]
        for landmark_id in spec.landmark_ids
    }
    order = sorted(
        range(len(spec.landmark_ids)),
        key=lambda index: (
            len({item.group_id for item in items_by_landmark[spec.landmark_ids[index]]}),
            index,
        ),
    )
    for index in order:
        landmark_id = spec.landmark_ids[index]
        items = items_by_landmark[landmark_id]
        if not items:
            continue
        try:
            part = assign_identity_splits(
                items,
                spec.seed + index,
                shares=identity_shares,
                min_groups=min_groups,
                pinned=pinned,
                minimum_images=minimum_images,
                restarts=SPLIT_RESTARTS,
                keep_first=frozen_images,
            )
        except DomainError:
            report.min_groups_unmet.append(landmark_id)
            part = assign_identity_splits(
                items,
                spec.seed + index,
                shares=identity_shares,
                min_groups=DEFAULT_MIN_GROUPS,
                pinned=pinned,
                minimum_images=minimum_images,
                restarts=SPLIT_RESTARTS,
                keep_first=frozen_images,
            )
        place(part)
    for status in (LabelStatus.DISTRACTOR_NEAR, LabelStatus.DISTRACTOR_FAR):
        items = [
            SplitItem(record["image_id"], record["source_group_id"])
            for record in survivors
            if record["label_status"] == status.value
        ]
        if items:
            place(
                assign_distractor_splits(
                    items,
                    spec.seed,
                    pinned=pinned,
                    restarts=SPLIT_RESTARTS,
                    shares=distractor_shares,
                    keep_first=frozen_images,
                )
            )
    ambiguous_items = [
        SplitItem(record["image_id"], record["source_group_id"])
        for record in survivors
        if record["label_status"] == LabelStatus.AMBIGUOUS.value
    ]
    if ambiguous_items:
        place(
            assign_identity_splits(
                ambiguous_items,
                spec.seed + 99,
                shares=ambiguous_shares,
                pinned=pinned,
                restarts=SPLIT_RESTARTS,
            )
        )

    for record in survivors:
        record["split"] = assignment.get(record["image_id"], Split.UNASSIGNED).value
        record["split_version"] = spec.split_version

    _exclude_cross_split_near_duplicates(survivors, hamming_threshold, report, twins_to_drop)

    for record in survivors:
        if record["record_stage"] != RecordStage.ADMITTED.value:
            continue
        split = record["split"]
        status = record["label_status"]
        if status == LabelStatus.PRIMARY.value:
            report.per_landmark[record["landmark_id"]][split] += 1
        elif status == LabelStatus.AMBIGUOUS.value:
            report.ambiguous[split] += 1
        else:
            report.distractors[status][split] += 1
    groups: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for record in survivors:
        if (
            record["record_stage"] == RecordStage.ADMITTED.value
            and record["label_status"] == LabelStatus.PRIMARY.value
        ):
            groups[record["landmark_id"]][record["split"]].add(record["source_group_id"])
    for landmark_id, per_split in groups.items():
        for split, group_ids in per_split.items():
            report.groups_per_landmark[landmark_id][split] = len(group_ids)
    for landmark_id in spec.landmark_ids:
        counts = report.per_landmark.get(landmark_id, Counter())
        short = {
            split.value: minimum - counts[split.value]
            for split, minimum in minimum_images.items()
            if counts[split.value] < minimum
        }
        if short:
            report.shortfalls[landmark_id] = short
    report.unreviewed_left_unassigned = sum(
        1
        for record in records
        if record.get("record_stage") == RecordStage.ADMITTED.value and record not in eligible
    )
    report.gallery_cap_violations = gallery_cap_violations(survivors)
    result = [
        record
        for record in records
        if not (
            record["record_stage"] == RecordStage.CANDIDATE.value
            and record["label_status"] == LabelStatus.UNLABELLED.value
            and record["candidate_id"] in twins_to_drop
        )
    ]
    return result, report


def _exclude_cross_split_near_duplicates(
    survivors: list[dict[str, Any]], threshold: int, report: SplitReport, twins_to_drop: set[str]
) -> None:
    def priority(record: Mapping[str, Any]) -> tuple[int, tuple[int, ...], str]:
        # Gallery members win (§5.2), then the record from the older dataset version (a frozen extension never
        # demotes an image the previous version admitted), then the lower image id.
        return (
            0 if record["split"] == Split.GALLERY.value else 1,
            _version_key(str(record.get("dataset_version") or "")),
            record["image_id"],
        )

    ordered = sorted((record for record in survivors if record.get("phash")), key=priority)
    kept: list[dict[str, Any]] = []
    for record in ordered:
        if record["record_stage"] != RecordStage.ADMITTED.value:
            continue
        clash = next(
            (
                other
                for other in kept
                if other["split"] != record["split"]
                and _hamming(other["phash"], record["phash"]) <= threshold
            ),
            None,
        )
        if clash is None:
            kept.append(record)
            continue
        _demote(record, ExclusionReason.DUPLICATE)
        twins_to_drop.add(record["candidate_id"])
        report.near_duplicates_excluded += 1


def gallery_cap_violations(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Identities whose gallery takes more than ``GALLERY_GROUP_CAP`` of its images from one photographer
    group (protocol §4 rule 4), measured on the gallery as assigned. With the corrected cap this happens
    only when images frozen by a previous version (rule 7) or a gallery with fewer than three groups make
    the rule unsatisfiable; it is reported here and fails Gate B, never silently accepted."""
    galleries: dict[str, Counter[str]] = defaultdict(Counter)
    for record in records:
        if (
            record.get("record_stage") == RecordStage.ADMITTED.value
            and record.get("label_status") == LabelStatus.PRIMARY.value
            and record.get("split") == Split.GALLERY.value
        ):
            galleries[str(record["landmark_id"])][str(record["source_group_id"])] += 1
    violations: list[dict[str, Any]] = []
    for landmark_id, counter in sorted(galleries.items()):
        total = sum(counter.values())
        group, count = counter.most_common(1)[0]
        if count > GALLERY_GROUP_CAP * total + 1e-9:
            violations.append(
                {
                    "landmark_id": landmark_id,
                    "group": group,
                    "images": count,
                    "gallery": total,
                    "share": round(count / total, 4),
                }
            )
    return violations


def frozen_assignment(previous: Sequence[dict[str, Any]]) -> tuple[dict[str, Split], set[str]]:
    """Group→split pins and the assigned image ids of a previous dataset version's manifest."""
    groups: dict[str, Split] = {}
    images: set[str] = set()
    for record in previous:
        if record.get("record_stage") != RecordStage.ADMITTED.value:
            continue
        split = Split(record.get("split") or Split.UNASSIGNED.value)
        if split is Split.UNASSIGNED:
            continue
        groups.setdefault(record["source_group_id"], split)
        images.add(record["image_id"])
    return groups, images


def _version_key(version: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in version.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)
