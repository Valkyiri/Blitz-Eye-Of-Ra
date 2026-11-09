"""Use case: Gate B readiness of a dataset version (DATASET_PROTOCOL.md §6), computed from the manifest.

Every requirement is checked against the records; nothing is inferred. The human label audit is reported
from an agreement file when one exists and is otherwise marked pending: agent labels never satisfy it.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from eye_of_ra.domain.agreement import KAPPA_LABEL_STATUS_MIN, KAPPA_LANDMARK_MIN
from eye_of_ra.domain.records import LabelStatus, RecordStage, Split
from eye_of_ra.domain.slice import SliceSpec

GATE_B_IMAGES: Mapping[str, int] = {"gallery": 40, "val": 10, "calib": 10, "test": 20}
GATE_B_GROUPS_TOTAL = 8
GATE_B_GROUPS_TEST = 3
GATE_B_SETS: Mapping[str, int] = {"distractor_near": 200, "distractor_far": 300, "ambiguous": 40}
GALLERY_GROUP_SHARE_LIMIT = 0.40
LEAK_CODES = ("MAN-GROUP-LEAK", "MAN-SESSION-LEAK")


def gate_b_report(
    records: Sequence[dict[str, Any]],
    spec: SliceSpec,
    *,
    validation_ok: bool,
    issue_codes: Mapping[str, int],
    agreement: Mapping[str, Any] | None,
    dataset_card_present: bool,
    near_duplicates_excluded: int | None,
) -> dict[str, Any]:
    admitted = [r for r in records if r.get("record_stage") == RecordStage.ADMITTED.value]
    assigned = [
        r for r in admitted if r.get("split") not in (None, Split.UNASSIGNED.value, Split.HOLDOUT.value)
    ]
    gaps: list[str] = []

    identities: dict[str, Any] = {}
    for landmark_id in spec.landmark_ids:
        own = [r for r in assigned if r.get("landmark_id") == landmark_id and r["label_status"] == "primary"]
        counts = Counter(r["split"] for r in own)
        groups = {r["source_group_id"] for r in own}
        test_groups = {r["source_group_id"] for r in own if r["split"] == Split.TEST.value}
        gallery = [r for r in own if r["split"] == Split.GALLERY.value]
        gallery_groups = Counter(r["source_group_id"] for r in gallery)
        top_group, top_count = gallery_groups.most_common(1)[0] if gallery_groups else (None, 0)
        top_share = top_count / len(gallery) if gallery else None
        holdout = sum(
            1
            for r in admitted
            if r.get("landmark_id") == landmark_id and r.get("split") == Split.HOLDOUT.value
        )
        shortfalls = {
            split: minimum - counts[split]
            for split, minimum in GATE_B_IMAGES.items()
            if counts[split] < minimum
        }
        group_shortfall = {
            "total": max(0, GATE_B_GROUPS_TOTAL - len(groups)),
            "test": max(0, GATE_B_GROUPS_TEST - len(test_groups)),
        }
        identities[landmark_id] = {
            "images": {split: counts[split] for split in GATE_B_IMAGES},
            "holdout": holdout,
            "groups_total": len(groups),
            "groups_test": len(test_groups),
            "shortfalls": shortfalls,
            "group_shortfalls": group_shortfall,
            "gallery_top_group": top_group,
            "gallery_top_group_share": top_share,
            "concentrated_gallery": bool(
                top_share is not None and top_share > GALLERY_GROUP_SHARE_LIMIT + 1e-9
            ),
        }
        if identities[landmark_id]["concentrated_gallery"]:
            gaps.append(
                f"{landmark_id}: largest gallery group {top_count}/{len(gallery)} = {top_share or 0.0:.1%} "
                f"exceeds the {GALLERY_GROUP_SHARE_LIMIT:.0%} cap"
            )
        for split, missing in shortfalls.items():
            gaps.append(f"{landmark_id}: {split} short by {missing}")
        if group_shortfall["total"]:
            gaps.append(f"{landmark_id}: {group_shortfall['total']} more distinct groups needed")
        if group_shortfall["test"]:
            gaps.append(f"{landmark_id}: {group_shortfall['test']} more test groups needed")

    sets: dict[str, Any] = {}
    for status, minimum in GATE_B_SETS.items():
        count = sum(1 for r in assigned if r["label_status"] == status)
        holdout = sum(
            1 for r in admitted if r["label_status"] == status and r.get("split") == Split.HOLDOUT.value
        )
        sets[status] = {
            "assigned": count,
            "holdout": holdout,
            "minimum": minimum,
            "shortfall": max(0, minimum - count),
        }
        if count < minimum:
            gaps.append(f"{status}: {count} assigned, {minimum} required")

    classes = Counter(str(r.get("license_class")) for r in admitted)
    non_admissible = sum(
        n for cls, n in classes.items() if cls not in {"public_domain", "permissive", "reciprocal"}
    )
    missing_attribution = sum(
        1 for r in admitted if r.get("license_class") != "public_domain" and not r.get("attribution_text")
    )
    if non_admissible:
        gaps.append(f"{non_admissible} admitted records with a non-admissible license class")
    if missing_attribution:
        gaps.append(f"{missing_attribution} non-public-domain records without attribution text")
    if not validation_ok:
        gaps.append("manifest does not validate")
    leaks = {code: issue_codes.get(code, 0) for code in LEAK_CODES}
    if any(leaks.values()):
        gaps.append("split leakage assertions fail")

    labelers = Counter(str(r.get("labeler")) for r in admitted)
    human = _human_audit_status(agreement)
    if human["status"] != "passed":
        gaps.append(f"human label audit {human['status']}")
    if not dataset_card_present:
        gaps.append("dataset card not published")

    return {
        "slice_id": spec.slice_id,
        "dataset_version": spec.dataset_version,
        "records": len(records),
        "admitted": len(admitted),
        "assigned": len(assigned),
        "identities": identities,
        "sets": sets,
        "license_census": {
            "classes": dict(classes),
            "non_admissible_admitted": non_admissible,
            "non_public_domain_without_attribution": missing_attribution,
        },
        "validation": {
            "ok": validation_ok,
            "leaks": leaks,
            "near_duplicates_excluded": near_duplicates_excluded,
        },
        "label_audit": {"labelers": dict(labelers), **human},
        "dataset_card_present": dataset_card_present,
        "gaps": gaps,
        "passes": not gaps,
    }


def _human_audit_status(agreement: Mapping[str, Any] | None) -> dict[str, Any]:
    if not agreement:
        return {
            "status": "pending",
            "detail": "no human agreement file; all labels are single-reviewer agent labels (D-Q19)",
            "kappa": None,
            "thresholds": {"landmark_id": KAPPA_LANDMARK_MIN, "label_status": KAPPA_LABEL_STATUS_MIN},
        }
    passes = agreement.get("passes")
    return {
        "status": "passed" if passes else ("failed" if passes is False else "pending"),
        "detail": (
            f"{agreement.get('items', 0)} items compared; {len(agreement.get('unanswered', []))} unanswered"
        ),
        "kappa": agreement.get("kappa"),
        "thresholds": agreement.get("thresholds"),
    }


def concentration_by_identity(records: Sequence[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Images per photographer group per identity over all assigned splits (for the source-concentration
    analysis)."""
    result: dict[str, Counter[str]] = defaultdict(Counter)
    for record in records:
        if (
            record.get("record_stage") == RecordStage.ADMITTED.value
            and record.get("label_status") == LabelStatus.PRIMARY.value
            and record.get("split") not in (None, Split.UNASSIGNED.value)
        ):
            result[record["landmark_id"]][record["source_group_id"]] += 1
    return {landmark: dict(counter.most_common()) for landmark, counter in sorted(result.items())}
