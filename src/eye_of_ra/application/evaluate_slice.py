"""Use case: baseline numbers on the frozen test split (PROJECT_SPEC.md §8, Milestone 4 acceptance check).

These are the reference numbers later milestones must beat; they are recorded, not reported as benchmarks.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from eye_of_ra.domain.ports import GalleryIndex, ImageEncoder, ImageSink
from eye_of_ra.domain.recognition import AbstentionPolicy, Identified, Unknown
from eye_of_ra.domain.records import LabelStatus, RecordStage, Split
from eye_of_ra.domain.taxonomy import LandmarkRegistry

_RECALL_K = 5
_SEARCH_K = 50


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def evaluate_slice(
    records: Sequence[dict[str, Any]],
    sink: ImageSink,
    encoder: ImageEncoder,
    index: GalleryIndex,
    policy: AbstentionPolicy,
    registry: LandmarkRegistry,
    split: Split = Split.TEST,
) -> dict[str, Any]:
    sites: Mapping[str, str] = {landmark.id: landmark.site_id for landmark in registry.landmarks}
    selected = [
        record
        for record in records
        if record.get("record_stage") == RecordStage.ADMITTED.value
        and record.get("split") == split.value
        and sink.exists(record["image_id"])
    ]
    primary_keys = ("n", "correct", "wrong", "abstained", "recall_at_5")
    primary: dict[str, int] = dict.fromkeys(primary_keys, 0)
    per_landmark: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(primary_keys, 0))
    confusions: Counter[tuple[str, str]] = Counter()
    distractors: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "false_accepts": 0})
    ambiguous: dict[str, int] = {"n": 0, "site_or_abstain_correct": 0}
    for start in range(0, len(selected), 16):
        batch = selected[start : start + 16]
        vectors = encoder.encode([sink.load(record["image_id"]) for record in batch])
        for record, vector in zip(batch, vectors, strict=True):
            hits = index.search(vector, _SEARCH_K)
            decision = policy.decide(hits, sites)
            status = LabelStatus(record["label_status"])
            if status is LabelStatus.PRIMARY:
                truth = record["landmark_id"]
                per_landmark[truth]["n"] += 1
                primary["n"] += 1
                top_k = {hit.landmark_id for hit in hits[:_RECALL_K]}
                if truth in top_k:
                    primary["recall_at_5"] += 1
                    per_landmark[truth]["recall_at_5"] += 1
                if isinstance(decision, Unknown):
                    primary["abstained"] += 1
                    per_landmark[truth]["abstained"] += 1
                elif decision.top.landmark_id == truth:
                    primary["correct"] += 1
                    per_landmark[truth]["correct"] += 1
                else:
                    primary["wrong"] += 1
                    per_landmark[truth]["wrong"] += 1
                    confusions[(truth, decision.top.landmark_id)] += 1
            elif status is LabelStatus.AMBIGUOUS:
                ambiguous["n"] += 1
                ok = isinstance(decision, Unknown) or (
                    isinstance(decision, Identified) and decision.top.site_id == record["site_id"]
                )
                ambiguous["site_or_abstain_correct"] += int(ok)
            else:
                distractors[status.value]["n"] += 1
                distractors[status.value]["false_accepts"] += int(isinstance(decision, Identified))
    return {
        "split": split.value,
        "policy": {"min_similarity": policy.min_similarity, "min_margin": policy.min_margin},
        "gallery_size": index.size,
        "primary": {
            **dict(primary),
            "accuracy_identified": _rate(primary["correct"], primary["n"]),
            "abstention_rate": _rate(primary["abstained"], primary["n"]),
            "error_rate": _rate(primary["wrong"], primary["n"]),
            "recall_at_5": _rate(primary["recall_at_5"], primary["n"]),
        },
        "per_landmark": {key: dict(value) for key, value in sorted(per_landmark.items())},
        "confusions": [
            {"truth": truth, "predicted": predicted, "count": n}
            for (truth, predicted), n in confusions.items()
        ],
        "distractors": {
            kind: {**dict(value), "false_acceptance_rate": _rate(value["false_accepts"], value["n"])}
            for kind, value in sorted(distractors.items())
        },
        "ambiguous": {
            **dict(ambiguous),
            "site_or_abstain_rate": _rate(ambiguous["site_or_abstain_correct"], ambiguous["n"]),
        },
        "note": "Baseline on the slice test split; not a benchmark (PROJECT_SPEC.md §8 M4).",
    }
