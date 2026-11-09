"""Retrieval evaluation values and metrics (AC-7, D-011): the question set record, hit-based Recall@k, MRR,
binary nDCG@k, cross-landmark contamination, abstention outcomes and a seeded percentile bootstrap.

Gold passages are chunk ids. Recall@k is 1 when any gold chunk ranks in the top k (AC-7 "Recall@5 of the gold
passage"); the fraction-of-gold variant is reported alongside as ``gold_coverage@k``.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import mean
from typing import Any, Final

from eye_of_ra.domain.errors import DomainError

EXPECT_ANSWER: Final = "answer"
EXPECT_ABSTAIN: Final = "abstain"
_BOOTSTRAP_SAMPLES: Final = 1000
_BOOTSTRAP_SEED: Final = 20261109
_CI_LOW: Final = 2.5
_CI_HIGH: Final = 97.5


@dataclass(frozen=True, slots=True)
class EvalQuestion:
    question_id: str
    question: str
    landmark_id: str | None
    gold_chunk_ids: tuple[str, ...]
    category: str
    expected: str = EXPECT_ANSWER
    lang: str = "en"
    notes: str = ""

    def __post_init__(self) -> None:
        if self.expected not in {EXPECT_ANSWER, EXPECT_ABSTAIN}:
            raise DomainError(f"question {self.question_id}: expected must be answer or abstain")
        if self.expected == EXPECT_ANSWER and not self.gold_chunk_ids:
            raise DomainError(f"question {self.question_id}: an answerable question needs gold passages")
        if self.expected == EXPECT_ABSTAIN and self.gold_chunk_ids:
            raise DomainError(f"question {self.question_id}: an abstain question cannot have gold passages")
        if not self.question.strip():
            raise DomainError(f"question {self.question_id}: empty text")


@dataclass(frozen=True, slots=True)
class RankingOutcome:
    """What one retrieval call returned for one question: ranked chunk ids with their landmark ids and
    support scores, the latency, and whether the evidence layer would abstain."""

    question_id: str
    ranked_chunk_ids: tuple[str, ...]
    ranked_landmark_ids: tuple[str, ...]
    supports: tuple[float, ...]
    latency_ms: float
    abstained: bool
    filter_landmark_ids: tuple[str, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)


def recall_at_k(ranked: Sequence[str], gold: Iterable[str], k: int) -> float:
    gold_set = set(gold)
    return 1.0 if any(chunk_id in gold_set for chunk_id in ranked[:k]) else 0.0


def gold_coverage_at_k(ranked: Sequence[str], gold: Iterable[str], k: int) -> float:
    gold_set = set(gold)
    if not gold_set:
        return 0.0
    return len(gold_set & set(ranked[:k])) / len(gold_set)


def reciprocal_rank(ranked: Sequence[str], gold: Iterable[str]) -> float:
    gold_set = set(gold)
    for index, chunk_id in enumerate(ranked, start=1):
        if chunk_id in gold_set:
            return 1.0 / index
    return 0.0


def ndcg_at_k(ranked: Sequence[str], gold: Iterable[str], k: int) -> float:
    gold_set = set(gold)
    if not gold_set:
        return 0.0
    dcg = sum(1.0 / math.log2(index + 1) for index, cid in enumerate(ranked[:k], start=1) if cid in gold_set)
    ideal = sum(1.0 / math.log2(index + 1) for index in range(1, min(len(gold_set), k) + 1))
    return dcg / ideal if ideal else 0.0


def contamination(ranked_landmark_ids: Sequence[str], landmark_id: str) -> float:
    """Share of returned passages that belong to another landmark (0 for an empty ranking)."""
    if not ranked_landmark_ids:
        return 0.0
    return sum(1 for other in ranked_landmark_ids if other != landmark_id) / len(ranked_landmark_ids)


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile (``q`` in 0..100) of a non-empty sequence."""
    if not values:
        raise DomainError("percentile of an empty sequence")
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def bootstrap_mean_ci(
    values: Sequence[float], samples: int = _BOOTSTRAP_SAMPLES, seed: int = _BOOTSTRAP_SEED
) -> tuple[float, float]:
    """Seeded percentile bootstrap of the mean over questions (questions are the resampling unit)."""
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)  # noqa: S311 - resampling, not a security context
    means = [mean(rng.choices(values, k=len(values))) for _ in range(samples)]
    return (percentile(means, _CI_LOW), percentile(means, _CI_HIGH))


def summarize_outcomes(
    questions: Sequence[EvalQuestion], outcomes: Sequence[RankingOutcome], k: int
) -> dict[str, Any]:
    """Aggregate metrics over answerable questions (ranking quality) and abstain questions (abstention),
    with exact denominators and bootstrap intervals for Recall@k and MRR."""
    by_id = {question.question_id: question for question in questions}
    recalls: list[float] = []
    recall_1: list[float] = []
    coverage: list[float] = []
    mrr: list[float] = []
    ndcg: list[float] = []
    contaminations: list[float] = []
    false_abstentions = 0
    latencies: list[float] = []
    per_category: dict[str, list[float]] = {}
    per_landmark: dict[str, list[float]] = {}
    abstain_total = 0
    abstain_correct = 0
    for outcome in outcomes:
        question = by_id[outcome.question_id.split("#", 1)[0]]
        latencies.append(outcome.latency_ms)
        if question.expected == EXPECT_ABSTAIN:
            abstain_total += 1
            abstain_correct += int(outcome.abstained)
            continue
        gold = question.gold_chunk_ids
        hit = recall_at_k(outcome.ranked_chunk_ids, gold, k)
        recalls.append(hit)
        recall_1.append(recall_at_k(outcome.ranked_chunk_ids, gold, 1))
        coverage.append(gold_coverage_at_k(outcome.ranked_chunk_ids, gold, k))
        mrr.append(reciprocal_rank(outcome.ranked_chunk_ids, gold))
        ndcg.append(ndcg_at_k(outcome.ranked_chunk_ids, gold, k))
        if question.landmark_id is not None:
            contaminations.append(contamination(outcome.ranked_landmark_ids, question.landmark_id))
            per_landmark.setdefault(question.landmark_id, []).append(hit)
        per_category.setdefault(question.category, []).append(hit)
        false_abstentions += int(outcome.abstained)
    summary: dict[str, Any] = {
        "k": k,
        "answerable_questions": len(recalls),
        "abstain_questions": abstain_total,
        f"recall@{k}": _mean_with_ci(recalls),
        "recall@1": _mean_with_ci(recall_1),
        f"gold_coverage@{k}": round(mean(coverage), 4) if coverage else None,
        "mrr": _mean_with_ci(mrr),
        f"ndcg@{k}": round(mean(ndcg), 4) if ndcg else None,
        "contamination_rate": round(mean(contaminations), 4) if contaminations else None,
        "false_abstentions": {"count": false_abstentions, "of": len(recalls)},
        "true_abstentions": {"count": abstain_correct, "of": abstain_total},
        "latency_ms": {
            "p50": round(percentile(latencies, 50), 3) if latencies else None,
            "p95": round(percentile(latencies, 95), 3) if latencies else None,
            "n": len(latencies),
        },
        f"recall@{k}_by_category": {
            name: {"recall": round(mean(hits), 4), "n": len(hits)}
            for name, hits in sorted(per_category.items())
        },
        f"recall@{k}_by_landmark": {
            name: {"recall": round(mean(hits), 4), "n": len(hits)}
            for name, hits in sorted(per_landmark.items())
        },
    }
    return summary


def paired_comparison(
    questions: Sequence[EvalQuestion],
    baseline: Sequence[RankingOutcome],
    candidate: Sequence[RankingOutcome],
    k: int,
) -> dict[str, Any]:
    """Per-question paired differences (candidate minus baseline) on answerable questions: wins, losses and
    ties on Recall@k, and seeded bootstrap intervals of the mean Recall@k and MRR differences."""
    by_id = {question.question_id: question for question in questions}
    base = {outcome.question_id: outcome for outcome in baseline}
    recall_diffs: list[float] = []
    mrr_diffs: list[float] = []
    wins = losses = ties = 0
    for outcome in candidate:
        question = by_id[outcome.question_id.split("#", 1)[0]]
        other = base.get(outcome.question_id)
        if other is None or question.expected == EXPECT_ABSTAIN:
            continue
        gold = question.gold_chunk_ids
        delta = recall_at_k(outcome.ranked_chunk_ids, gold, k) - recall_at_k(other.ranked_chunk_ids, gold, k)
        recall_diffs.append(delta)
        mrr_diffs.append(
            reciprocal_rank(outcome.ranked_chunk_ids, gold) - reciprocal_rank(other.ranked_chunk_ids, gold)
        )
        wins += delta > 0
        losses += delta < 0
        ties += delta == 0
    return {
        "paired_questions": len(recall_diffs),
        f"recall@{k}_wins": wins,
        f"recall@{k}_losses": losses,
        f"recall@{k}_ties": ties,
        f"recall@{k}_difference": _mean_with_ci(recall_diffs),
        "mrr_difference": _mean_with_ci(mrr_diffs),
    }


def _mean_with_ci(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"mean": None, "ci95": None, "n": 0}
    low, high = bootstrap_mean_ci(values)
    return {"mean": round(mean(values), 4), "ci95": [round(low, 4), round(high, 4)], "n": len(values)}
