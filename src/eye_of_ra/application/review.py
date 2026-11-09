"""Use case: apply label review decisions to admitted records (DATASET_PROTOCOL.md C5).

``keep`` turns a provisional label into a reviewed one (``certain`` for primary records); ``exclude`` demotes
the record to an excluded candidate while keeping its hash fields for audit.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.records import ExclusionReason, LabelStatus, RecordStage, Split, ViewType, image_id_for


@dataclass(frozen=True, slots=True)
class ReviewDecision:
    action: str
    reason: ExclusionReason | None = None
    view_type: ViewType | None = None

    def __post_init__(self) -> None:
        if self.action not in {"keep", "exclude"}:
            raise DomainError(f"review action must be keep or exclude, got {self.action!r}")
        if self.action == "exclude" and self.reason is None:
            raise DomainError("an exclude decision needs an exclusion reason")


@dataclass
class ReviewStats:
    kept: int = 0
    excluded: Counter[str] = field(default_factory=Counter)
    unknown_image_ids: list[str] = field(default_factory=list)
    already_excluded: int = 0
    still_unreviewed: int = 0


def parse_review(data: Mapping[str, Any]) -> tuple[str, dict[str, ReviewDecision]]:
    labeler = str(data.get("labeler") or "")
    if not labeler:
        raise DomainError("review file needs a labeler")
    decisions: dict[str, ReviewDecision] = {}
    for image_id, raw in dict(data.get("decisions", {})).items():
        reason = raw.get("reason")
        view_type = raw.get("view_type")
        decisions[image_id] = ReviewDecision(
            action=str(raw.get("action", "")),
            reason=ExclusionReason(reason) if reason else None,
            view_type=ViewType(view_type) if view_type else None,
        )
    return labeler, decisions


def apply_review(
    records: list[dict[str, Any]], decisions: Mapping[str, ReviewDecision], labeler: str, labeled_at: str
) -> tuple[list[dict[str, Any]], ReviewStats]:
    stats = ReviewStats()
    by_image = {record["image_id"]: record for record in records if record.get("image_id")}
    # A demoted record loses its image_id but keeps its sha256, so a decision from an earlier review round
    # still resolves and is reported as already applied rather than unknown (the review file is cumulative).
    previously_excluded = {
        image_id_for(record["sha256"])
        for record in records
        if record.get("label_status") == LabelStatus.EXCLUDED.value and record.get("sha256")
    }
    stats.already_excluded = len(set(decisions) & (previously_excluded - set(by_image)))
    stats.unknown_image_ids = sorted(set(decisions) - set(by_image) - previously_excluded)
    drop_candidate_twins: set[str] = set()
    for image_id, decision in decisions.items():
        record = by_image.get(image_id)
        if record is None:
            continue
        record["review_status"] = "reviewed"
        record["labeler"] = labeler
        record["labeled_at"] = labeled_at
        if decision.action == "keep":
            if record["label_status"] == LabelStatus.PRIMARY.value:
                record["label_confidence"] = "certain"
            if decision.view_type is not None:
                record["view_type"] = decision.view_type.value
            stats.kept += 1
            continue
        assert decision.reason is not None  # noqa: S101 - guaranteed by ReviewDecision.__post_init__
        _demote_to_excluded(record, decision.reason)
        drop_candidate_twins.add(record["candidate_id"])
        stats.excluded[decision.reason.value] += 1
    result = [
        record
        for record in records
        if not (
            record["record_stage"] == RecordStage.CANDIDATE.value
            and record["label_status"] == LabelStatus.UNLABELLED.value
            and record["candidate_id"] in drop_candidate_twins
        )
    ]
    stats.still_unreviewed = sum(
        1
        for record in result
        if record["record_stage"] == RecordStage.ADMITTED.value and record.get("review_status") != "reviewed"
    )
    return result, stats


def _demote_to_excluded(record: dict[str, Any], reason: ExclusionReason) -> None:
    record["record_stage"] = RecordStage.CANDIDATE.value
    record["label_status"] = LabelStatus.EXCLUDED.value
    record["exclusion_reason"] = reason.value
    record["split"] = Split.UNASSIGNED.value
    for key in ("image_id", "split_version", "label_confidence"):
        record.pop(key, None)
