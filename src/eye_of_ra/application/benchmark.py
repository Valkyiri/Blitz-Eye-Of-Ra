"""Use case: compare recognizers and unknown-detection rules on cached embeddings (Milestone 5).

Protocol: gallery fits the recognizer; ``val`` ranks recognizers on known-landmark accuracy; ``calib`` fits
every abstention threshold at the false-rejection target and measures unknown detection for selection;
``test`` is touched only in the ``final`` phase with thresholds carried over from calib; ``holdout`` is
never read. Selection is a fixed rule applied to calib and val numbers (``select_candidate``), written down
before any test number exists.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from eye_of_ra.domain.embeddings import EmbeddingSet
from eye_of_ra.domain.metrics import (
    auroc,
    classification_report,
    confusion_matrix,
    group_bootstrap_interval,
    quantile,
    rate,
    reliability,
    risk_coverage_curve,
)
from eye_of_ra.domain.ports import Recognizer
from eye_of_ra.domain.recognition import Identified
from eye_of_ra.domain.records import LabelStatus, RecordStage, Split
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule, ranked_scores, unknown_score
from eye_of_ra.domain.split_access import FrozenSplitGrant, require_access

DEFAULT_FRR_TARGET = 0.05
DEFAULT_RULES: tuple[ScoreRule, ...] = (
    ScoreRule.MAX_SCORE,
    ScoreRule.MARGIN,
    ScoreRule.COMBINED,
    ScoreRule.SIMILARITY_AND_MARGIN,
)
BASELINE_RECOGNIZER = "nearest_neighbour"
BASELINE_RULE = ScoreRule.SIMILARITY_AND_MARGIN
# The selection phase scores these splits only; the frozen test split is scored solely when a caller names
# it (final evaluation). Holdout is reserved and is never scored by any path.
SELECTION_SPLITS: tuple[Split, ...] = (Split.VAL, Split.CALIB)
SCORABLE_SPLITS: frozenset[Split] = frozenset({Split.VAL, Split.CALIB, Split.TEST})
_BOOTSTRAP_SEED = 20261109
_BOOTSTRAP_SAMPLES = 500


@dataclass(frozen=True, slots=True)
class Candidate:
    encoder: str
    recognizer: str
    rule: ScoreRule

    @property
    def key(self) -> str:
        return f"{self.encoder} | {self.recognizer} | {self.rule.value}"


@dataclass(frozen=True, slots=True)
class ScoredImage:
    image_id: str
    group_id: str
    split: Split
    status: LabelStatus
    truth: str | None
    site_id: str | None
    distractor_category: str | None
    identity_scores: dict[str, float]


def admitted_with_embeddings(
    records: Sequence[dict[str, Any]], embeddings: EmbeddingSet
) -> tuple[list[dict[str, Any]], int]:
    available = set(embeddings.image_ids)
    selected = [
        record
        for record in records
        if record.get("record_stage") == RecordStage.ADMITTED.value and record["image_id"] in available
    ]
    skipped = sum(
        1
        for record in records
        if record.get("record_stage") == RecordStage.ADMITTED.value and record["image_id"] not in available
    )
    return selected, skipped


def fit_and_score(
    records: Sequence[dict[str, Any]],
    embeddings: EmbeddingSet,
    recognizer: Recognizer,
    splits: Collection[Split] = SELECTION_SPLITS,
    *,
    access: FrozenSplitGrant | None = None,
) -> tuple[list[ScoredImage], dict[str, float]]:
    """Fit on the gallery split (certain primary labels) and score the images of ``splits`` only. The default
    scores val and calib (selection); the frozen test split is scored only for a caller that holds a grant
    of the test-access protocol (``domain.split_access``, D-033). Holdout, unassigned and gallery images are
    never scored and asking for them is an error. Returns the scored images and timing in seconds."""
    requested = set(splits)
    forbidden = requested - SCORABLE_SPLITS
    if forbidden:
        names = ", ".join(sorted(split.value for split in forbidden))
        raise ValueError(f"split(s) {names} are never scored (holdout is reserved; gallery is the index)")
    require_access(requested, access)
    vectors = embeddings.as_mapping()
    gallery = [
        record
        for record in records
        if record["split"] == Split.GALLERY.value
        and record["label_status"] == LabelStatus.PRIMARY.value
        and record.get("label_confidence") == "certain"
    ]
    if not gallery:
        raise ValueError("no gallery images with embeddings")
    started = time.perf_counter()
    recognizer.fit([vectors[r["image_id"]] for r in gallery], [r["landmark_id"] for r in gallery])
    fit_seconds = time.perf_counter() - started
    wanted = {split.value for split in requested}
    queries = [record for record in records if record["split"] in wanted]
    started = time.perf_counter()
    scored = [
        ScoredImage(
            image_id=record["image_id"],
            group_id=record["source_group_id"],
            split=Split(record["split"]),
            status=LabelStatus(record["label_status"]),
            truth=record.get("landmark_id"),
            site_id=record.get("site_id"),
            distractor_category=record.get("distractor_category"),
            identity_scores=recognizer.scores(vectors[record["image_id"]]),
        )
        for record in queries
    ]
    score_seconds = (time.perf_counter() - started) / len(queries) if queries else 0.0
    return scored, {"fit_seconds": fit_seconds, "score_seconds_per_image": score_seconds}


def fit_policy(
    scored: Sequence[ScoredImage], rule: ScoreRule, score_floor: float, frr_target: float = DEFAULT_FRR_TARGET
) -> RecognitionPolicy:
    """Thresholds from calib known images only: the ``frr_target`` quantile of the rule score (and of the
    margin for the two-threshold baseline rule)."""
    known = [s for s in scored if s.split is Split.CALIB and s.status is LabelStatus.PRIMARY]
    if not known:
        raise ValueError("no known calib images to fit thresholds on")
    rule_scores = [unknown_score(s.identity_scores, rule, score_floor) for s in known]
    threshold = quantile(rule_scores, frr_target)
    min_margin = 0.0
    if rule is ScoreRule.SIMILARITY_AND_MARGIN:
        min_margin = max(
            0.0,
            quantile(
                [unknown_score(s.identity_scores, ScoreRule.MARGIN, score_floor) for s in known], frr_target
            ),
        )
    return RecognitionPolicy(rule=rule, threshold=threshold, min_margin=min_margin, score_floor=score_floor)


def recognition_metrics(scored: Iterable[ScoredImage], split: Split, labels: Sequence[str]) -> dict[str, Any]:
    """Closed-set view on known images of ``split``: top-1 argmax, no abstention."""
    known = [s for s in scored if s.split is split and s.status is LabelStatus.PRIMARY and s.identity_scores]
    truths = [str(s.truth) for s in known]
    predictions: list[str | None] = [ranked_scores(s.identity_scores)[0][0] for s in known]
    reports, macro_f1, accuracy = classification_report(truths, predictions, labels)
    return {
        "n": len(known),
        "top1_accuracy": accuracy,
        "macro_f1": macro_f1,
        "per_landmark": {
            label: {
                "support": report.support,
                "precision": report.precision,
                "recall": report.recall,
                "f1": report.f1,
            }
            for label, report in reports.items()
        },
        "confusion": confusion_matrix(truths, predictions),
    }


def _accepted(policy: RecognitionPolicy, image: ScoredImage) -> bool:
    return isinstance(policy.decide(image.identity_scores, {}), Identified)


def _top(image: ScoredImage) -> str | None:
    ranked = ranked_scores(image.identity_scores)
    return ranked[0][0] if ranked else None


def abstention_metrics(
    scored: Sequence[ScoredImage],
    split: Split,
    policy: RecognitionPolicy,
    labels: Sequence[str],
    sites: Mapping[str, str] | None = None,
    *,
    with_intervals: bool = False,
) -> dict[str, Any]:
    """Open-set metrics on ``split`` under ``policy``: known false-rejection rate, accuracy among accepted
    knowns and over all knowns (abstention counts as a miss), macro-F1 with abstentions as misses, per
    distractor set false acceptance and AUROC, per-category acceptance, ambiguous handling, risk-coverage and
    reliability. Intervals are group-aware bootstrap percentiles (95%)."""
    images = [s for s in scored if s.split is split]
    known = [s for s in images if s.status is LabelStatus.PRIMARY]
    near = [s for s in images if s.status is LabelStatus.DISTRACTOR_NEAR]
    far = [s for s in images if s.status is LabelStatus.DISTRACTOR_FAR]
    ambiguous = [s for s in images if s.status is LabelStatus.AMBIGUOUS]

    def rule_score(s: ScoredImage) -> float:
        return unknown_score(s.identity_scores, policy.rule, policy.score_floor)

    accepted_known = [s for s in known if _accepted(policy, s)]
    correct_accepted = [s for s in accepted_known if _top(s) == s.truth]
    predictions: list[str | None] = [(_top(s) if _accepted(policy, s) else None) for s in known]
    reports, macro_f1, accuracy_all = classification_report(
        [str(s.truth) for s in known], predictions, labels
    )
    per_landmark: dict[str, dict[str, Any]] = {}
    for label in labels:
        own = [s for s in known if s.truth == label]
        own_accepted = [s for s in own if _accepted(policy, s)]
        per_landmark[label] = {
            "n": len(own),
            "correct": sum(1 for s in own_accepted if _top(s) == label),
            "wrong": sum(1 for s in own_accepted if _top(s) != label),
            "abstained": len(own) - len(own_accepted),
            "precision": reports[label].precision,
            "recall": reports[label].recall,
            "f1": reports[label].f1,
        }
    confusions = Counter((str(s.truth), str(_top(s))) for s in accepted_known if _top(s) != s.truth)

    def distractor_block(items: Sequence[ScoredImage]) -> dict[str, Any]:
        accepted = [s for s in items if _accepted(policy, s)]
        by_category: dict[str, dict[str, Any]] = {}
        for category in sorted({str(s.distractor_category) for s in items}):
            members = [s for s in items if str(s.distractor_category) == category]
            members_accepted = [s for s in members if _accepted(policy, s)]
            by_category[category] = {
                "n": len(members),
                "false_accepts": len(members_accepted),
                "accepted_as": dict(Counter(str(_top(s)) for s in members_accepted)),
            }
        return {
            "n": len(items),
            "false_accepts": len(accepted),
            "false_acceptance_rate": rate(len(accepted), len(items)),
            "auroc_vs_known": auroc([rule_score(s) for s in known], [rule_score(s) for s in items]),
            "by_category": by_category,
        }

    ambiguous_ok = [
        s for s in ambiguous if not _accepted(policy, s) or (sites or {}).get(str(_top(s))) == s.site_id
    ]
    unknown_scores = [rule_score(s) for s in near + far]
    curve = risk_coverage_curve([(rule_score(s), _top(s) == s.truth) for s in known], unknown_scores)
    bins, ece = reliability(
        [policy.confidence_for(rule_score(s)) for s in accepted_known],
        [_top(s) == s.truth for s in accepted_known],
    )
    result: dict[str, Any] = {
        "n_known": len(known),
        "false_rejections": len(known) - len(accepted_known),
        "false_rejection_rate": rate(len(known) - len(accepted_known), len(known)),
        "accepted_known": len(accepted_known),
        "accuracy_among_accepted": rate(len(correct_accepted), len(accepted_known)),
        "accuracy_all_known": accuracy_all,
        "macro_f1_with_abstention": macro_f1,
        "per_landmark": per_landmark,
        "confusions": [{"truth": t, "predicted": p, "count": n} for (t, p), n in sorted(confusions.items())],
        "near_ood": distractor_block(near),
        "far_ood": distractor_block(far),
        "ambiguous": {
            "n": len(ambiguous),
            "site_or_abstain_correct": len(ambiguous_ok),
            "site_or_abstain_rate": rate(len(ambiguous_ok), len(ambiguous)),
        },
        "risk_coverage": [
            {
                "threshold": p.threshold,
                "coverage": p.coverage,
                "risk": p.risk,
                "accepted_known": p.accepted_known,
                "accepted_unknown": p.accepted_unknown,
            }
            for p in curve
        ],
        "reliability": {
            "ece": ece,
            "bins": [
                {
                    "lower": b.lower,
                    "upper": b.upper,
                    "count": b.count,
                    "mean_confidence": b.mean_confidence,
                    "accuracy": b.accuracy,
                }
                for b in bins
            ],
        },
    }
    if with_intervals:
        result["intervals_95"] = {
            "false_rejection_rate": group_bootstrap_interval(
                [(s.group_id, not _accepted(policy, s)) for s in known],
                _mean_of_bools,
                _BOOTSTRAP_SEED,
                _BOOTSTRAP_SAMPLES,
            ),
            "near_false_acceptance_rate": group_bootstrap_interval(
                [(s.group_id, _accepted(policy, s)) for s in near],
                _mean_of_bools,
                _BOOTSTRAP_SEED,
                _BOOTSTRAP_SAMPLES,
            ),
            "far_false_acceptance_rate": group_bootstrap_interval(
                [(s.group_id, _accepted(policy, s)) for s in far],
                _mean_of_bools,
                _BOOTSTRAP_SEED,
                _BOOTSTRAP_SAMPLES,
            ),
            "accuracy_all_known": group_bootstrap_interval(
                [(s.group_id, _accepted(policy, s) and _top(s) == s.truth) for s in known],
                _mean_of_bools,
                _BOOTSTRAP_SEED,
                _BOOTSTRAP_SAMPLES,
            ),
        }
    return result


def _mean_of_bools(values: Sequence[object]) -> float | None:
    return rate(sum(1 for v in values if v), len(values))


def run_benchmark(
    records: Sequence[dict[str, Any]],
    embeddings: Mapping[str, EmbeddingSet],
    recognizer_factory: Callable[[str], Recognizer],
    recognizer_names: Sequence[str],
    labels: Sequence[str],
    sites: Mapping[str, str],
    *,
    rules: Sequence[ScoreRule] = DEFAULT_RULES,
    frr_target: float = DEFAULT_FRR_TARGET,
    final: bool = False,
    final_candidates: Sequence[Candidate] = (),
    access: FrozenSplitGrant | None = None,
) -> dict[str, Any]:
    """Selection phase: val recognition and calib abstention metrics for every candidate; test and holdout
    images are not scored at all. Final phase: the given candidates on the frozen test split with calib
    thresholds and bootstrap intervals; it scores test images and therefore needs ``access``, a grant of the
    test-access protocol (D-033). Holdout is never scored."""
    splits = (*SELECTION_SPLITS, Split.TEST) if final else SELECTION_SPLITS
    results: dict[str, Any] = {
        "frr_target": frr_target,
        "phase": "final" if final else "select",
        "scored_splits": [split.value for split in splits],
        "encoders": {},
        "candidates": {},
    }
    scored_cache: dict[tuple[str, str], tuple[list[ScoredImage], dict[str, float], float]] = {}
    for model_id, embedding_set in embeddings.items():
        selected, skipped = admitted_with_embeddings(records, embedding_set)
        results["encoders"][model_id] = {
            "seconds_per_image": embedding_set.seconds_per_image,
            "dimension": len(embedding_set.vectors[0]) if embedding_set.vectors else 0,
            "admitted_with_embeddings": len(selected),
            "admitted_without_embeddings": skipped,
        }
        for name in recognizer_names:
            recognizer = recognizer_factory(name)
            scored, timing = fit_and_score(selected, embedding_set, recognizer, splits, access=access)
            scored_cache[(model_id, name)] = (scored, timing, recognizer.score_floor)
    wanted = {(c.encoder, c.recognizer, c.rule) for c in final_candidates} if final else None
    for (model_id, name), (scored, timing, floor) in scored_cache.items():
        val_metrics = recognition_metrics(scored, Split.VAL, labels)
        for rule in rules:
            candidate = Candidate(model_id, name, rule)
            if wanted is not None and (model_id, name, rule) not in wanted:
                continue
            policy = fit_policy(scored, rule, floor, frr_target)
            entry: dict[str, Any] = {
                "encoder": model_id,
                "recognizer": name,
                "rule": rule.value,
                "policy": {
                    "threshold": policy.threshold,
                    "min_margin": policy.min_margin,
                    "score_floor": floor,
                },
                "timing": timing,
                "val": val_metrics,
                "calib": abstention_metrics(scored, Split.CALIB, policy, labels, sites),
            }
            if final:
                entry["test"] = abstention_metrics(
                    scored, Split.TEST, policy, labels, sites, with_intervals=True
                )
            results["candidates"][candidate.key] = entry
    if not final:
        results["selection"] = select_candidate(results["candidates"])
    return results


def select_candidate(candidates: Mapping[str, dict[str, Any]], tolerance: float = 0.02) -> dict[str, Any]:
    """Pre-registered rule: among candidates whose val macro-F1 is within ``tolerance`` of the best, choose
    the lowest calib near-OOD false-acceptance rate at the FRR target; ties go to lower far-OOD FAR, then
    higher val macro-F1, then lower recognizer scoring latency (encoder latency is not part of the rule and
    is reported separately). Baseline-first (D-016): the baseline wins remaining ties."""
    if not candidates:
        return {"selected": None, "reason": "no candidates"}
    best_f1 = max((entry["val"]["macro_f1"] or 0.0) for entry in candidates.values())
    eligible = {
        key: entry
        for key, entry in candidates.items()
        if (entry["val"]["macro_f1"] or 0.0) >= best_f1 - tolerance
    }

    def sort_key(item: tuple[str, dict[str, Any]]) -> tuple[float, float, float, float, int]:
        _key, entry = item
        calib = entry["calib"]
        is_baseline = entry["recognizer"] == BASELINE_RECOGNIZER and entry["rule"] == BASELINE_RULE.value
        return (
            calib["near_ood"]["false_acceptance_rate"]
            if calib["near_ood"]["false_acceptance_rate"] is not None
            else 1.0,
            calib["far_ood"]["false_acceptance_rate"]
            if calib["far_ood"]["false_acceptance_rate"] is not None
            else 1.0,
            -(entry["val"]["macro_f1"] or 0.0),
            entry["timing"].get("score_seconds_per_image", 0.0),
            0 if is_baseline else 1,
        )

    ranked = sorted(eligible.items(), key=sort_key)
    return {
        "rule": "lowest calib near-OOD FAR at the FRR target among candidates within "
        f"{tolerance} val macro-F1 of the best; ties: far-OOD FAR, val macro-F1, latency, baseline",
        "best_val_macro_f1": best_f1,
        "eligible": [key for key, _ in ranked],
        "selected": ranked[0][0] if ranked else None,
        "selected_calib_near_far": ranked[0][1]["calib"]["near_ood"]["false_acceptance_rate"]
        if ranked
        else None,
    }


def group_counts(scored: Iterable[ScoredImage]) -> dict[str, int]:
    counts: dict[str, set[str]] = defaultdict(set)
    for image in scored:
        counts[image.split.value].add(image.group_id)
    return {split: len(groups) for split, groups in counts.items()}
