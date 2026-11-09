"""Use case: fit the abstention thresholds on the calib split (D-006; DATASET_PROTOCOL.md §8.1).

``min_similarity`` is the 5th percentile of in-distribution top-1 similarities (targets a 5% false-rejection
rate) and ``min_margin`` the 5th percentile of in-distribution top-1/top-2 identity margins. The resulting
false-acceptance rates on calib distractors are reported, not optimised: a baseline, not a calibrated
guarantee.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from eye_of_ra.domain.ports import GalleryIndex, ImageEncoder, ImageSink
from eye_of_ra.domain.recognition import AbstentionPolicy, Identified
from eye_of_ra.domain.records import LabelStatus, RecordStage, Split

RANKING_ONLY = AbstentionPolicy(min_similarity=-1.0, min_margin=0.0)
DEFAULT_QUANTILE = 0.05
_SEARCH_K = 50


def quantile(values: Sequence[float], q: float) -> float:
    if not values:
        raise ValueError("cannot take a quantile of no values")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.floor(q * (len(ordered) - 1))))
    return ordered[index]


def score_records(
    records: Sequence[dict[str, Any]],
    sink: ImageSink,
    encoder: ImageEncoder,
    index: GalleryIndex,
    sites: Mapping[str, str],
) -> list[tuple[dict[str, Any], float, float, str | None]]:
    """For each record: (record, top similarity, top-1/top-2 margin, top landmark id)."""
    present = [record for record in records if sink.exists(record["image_id"])]
    results: list[tuple[dict[str, Any], float, float, str | None]] = []
    for start in range(0, len(present), 16):
        batch = present[start : start + 16]
        vectors = encoder.encode([sink.load(record["image_id"]) for record in batch])
        for record, vector in zip(batch, vectors, strict=True):
            hypotheses = RANKING_ONLY.rank(index.search(vector, _SEARCH_K), sites)
            if not hypotheses:
                results.append((record, -1.0, 0.0, None))
                continue
            top = hypotheses[0].score
            runner_up = hypotheses[1].score if len(hypotheses) > 1 else -1.0
            results.append((record, top, top - runner_up, hypotheses[0].landmark_id))
    return results


def calibrate(
    records: Sequence[dict[str, Any]],
    sink: ImageSink,
    encoder: ImageEncoder,
    index: GalleryIndex,
    sites: Mapping[str, str],
    q: float = DEFAULT_QUANTILE,
) -> tuple[AbstentionPolicy, dict[str, Any]]:
    calib = [
        record
        for record in records
        if record.get("record_stage") == RecordStage.ADMITTED.value
        and record.get("split") == Split.CALIB.value
    ]
    in_distribution = [record for record in calib if record["label_status"] == LabelStatus.PRIMARY.value]
    distractors = [record for record in calib if LabelStatus(record["label_status"]).is_distractor]
    scored_in = score_records(in_distribution, sink, encoder, index, sites)
    scored_out = score_records(distractors, sink, encoder, index, sites)
    if not scored_in:
        raise ValueError("no in-distribution calib records with stored images")
    min_similarity = quantile([top for _, top, _, _ in scored_in], q)
    min_margin = max(0.0, quantile([margin for _, _, margin, _ in scored_in], q))
    policy = AbstentionPolicy(min_similarity=min_similarity, min_margin=min_margin)

    def accepted(top: float, margin: float) -> bool:
        return top >= policy.min_similarity and margin >= policy.min_margin

    false_rejections = sum(1 for _, top, margin, _ in scored_in if not accepted(top, margin))
    by_kind: dict[str, dict[str, int]] = {}
    for record, top, margin, _ in scored_out:
        kind = record["label_status"]
        bucket = by_kind.setdefault(kind, {"n": 0, "false_accepts": 0})
        bucket["n"] += 1
        bucket["false_accepts"] += int(accepted(top, margin))
    report: dict[str, Any] = {
        "quantile": q,
        "min_similarity": policy.min_similarity,
        "min_margin": policy.min_margin,
        "in_distribution": {
            "n": len(scored_in),
            "false_rejections": false_rejections,
            "false_rejection_rate": false_rejections / len(scored_in),
            "top1_identity_correct": sum(1 for r, _, _, top_id in scored_in if top_id == r["landmark_id"]),
        },
        "distractors": {
            kind: {
                **bucket,
                "false_acceptance_rate": bucket["false_accepts"] / bucket["n"] if bucket["n"] else None,
            }
            for kind, bucket in by_kind.items()
        },
        "search_k": _SEARCH_K,
        "note": "Thresholds are empirical quantiles on the calib split; confidence is a monotone rescaling, "
        "not a calibrated probability (D-006, baseline).",
    }
    if isinstance(policy.decide([], sites), Identified):  # pragma: no cover - defensive sanity check
        raise ValueError("policy must abstain with no hits")
    return policy, report
