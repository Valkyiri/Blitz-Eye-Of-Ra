"""Retrieval metrics, question-set records and outcome summaries (synthetic values)."""

from __future__ import annotations

import pytest

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.retrieval_metrics import (
    EvalQuestion,
    RankingOutcome,
    bootstrap_mean_ci,
    contamination,
    gold_coverage_at_k,
    ndcg_at_k,
    paired_comparison,
    percentile,
    recall_at_k,
    reciprocal_rank,
    summarize_outcomes,
)


def test_ranking_metrics() -> None:
    ranked = ["c1", "c2", "c3", "c4", "c5", "c6"]
    assert recall_at_k(ranked, ["c3"], 5) == 1.0 and recall_at_k(ranked, ["c6"], 5) == 0.0
    assert gold_coverage_at_k(ranked, ["c1", "c6"], 5) == 0.5 and gold_coverage_at_k(ranked, [], 5) == 0.0
    assert reciprocal_rank(ranked, ["c3"]) == pytest.approx(1 / 3) and reciprocal_rank(ranked, ["zz"]) == 0.0
    assert ndcg_at_k(["c3", "x", "y"], ["c3"], 5) == 1.0
    assert 0 < ndcg_at_k(["x", "c3"], ["c3"], 5) < 1
    assert ndcg_at_k(ranked, [], 5) == 0.0
    assert contamination(["lm_a", "lm_b", "lm_a", "lm_c"], "lm_a") == 0.5 and contamination([], "lm_a") == 0.0


def test_percentile_and_bootstrap() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert percentile(values, 50) == 3.0 and percentile(values, 95) == 5.0 and percentile(values, 0) == 1.0
    low, high = bootstrap_mean_ci([0.0, 1.0, 1.0, 1.0], samples=200, seed=1)
    assert 0.0 <= low <= 0.75 <= high <= 1.0
    assert bootstrap_mean_ci([]) == (0.0, 0.0)
    with pytest.raises(DomainError):
        percentile([], 50)


def test_eval_question_invariants() -> None:
    EvalQuestion("q1", "Who built it?", "lm_a", ("c1",), "history")
    EvalQuestion("q2", "What is the ticket price?", "lm_a", (), "visitor", expected="abstain")
    with pytest.raises(DomainError):
        EvalQuestion("q3", "No gold", "lm_a", (), "history")
    with pytest.raises(DomainError):
        EvalQuestion("q4", "Gold on abstain", "lm_a", ("c1",), "history", expected="abstain")
    with pytest.raises(DomainError):
        EvalQuestion("q5", "Bad expectation", "lm_a", ("c1",), "history", expected="maybe")
    with pytest.raises(DomainError):
        EvalQuestion("q6", "   ", "lm_a", ("c1",), "history")


def test_summary_reports_exact_denominators_abstentions_and_breakdowns() -> None:
    questions = [
        EvalQuestion("q1", "a", "lm_a", ("c1",), "identity"),
        EvalQuestion("q2", "b", "lm_a", ("c9",), "history"),
        EvalQuestion("q3", "c", "lm_b", (), "visitor", expected="abstain"),
        EvalQuestion("q4", "d", None, (), "unsupported", expected="abstain"),
    ]
    outcomes = [
        RankingOutcome("q1", ("c1", "c2"), ("lm_a", "lm_b"), (0.8, 0.1), 1.0, False),
        RankingOutcome("q2", ("c2",), ("lm_a",), (0.2,), 3.0, True),
        RankingOutcome("q3", (), (), (), 2.0, True),
        RankingOutcome("q4", ("c5",), ("lm_a",), (0.9,), 4.0, False),
    ]
    summary = summarize_outcomes(questions, outcomes, k=5)
    assert summary["answerable_questions"] == 2 and summary["abstain_questions"] == 2
    assert summary["recall@5"]["mean"] == 0.5 and summary["recall@5"]["n"] == 2
    assert summary["mrr"]["mean"] == 0.5
    assert summary["contamination_rate"] == 0.25
    assert summary["false_abstentions"] == {"count": 1, "of": 2}
    assert summary["true_abstentions"] == {"count": 1, "of": 2}
    assert summary["latency_ms"]["p95"] == 4.0 and summary["latency_ms"]["n"] == 4
    assert summary["recall@5_by_category"]["identity"] == {"recall": 1.0, "n": 1}
    assert summary["recall@5_by_landmark"]["lm_a"] == {"recall": 0.5, "n": 2}


def test_paired_comparison_counts_wins_losses_and_ties_on_answerable_questions() -> None:
    questions = [
        EvalQuestion("q1", "a", "lm_a", ("c1",), "identity"),
        EvalQuestion("q2", "b", "lm_a", ("c2",), "history"),
        EvalQuestion("q3", "c", "lm_a", ("c3",), "history"),
        EvalQuestion("q4", "d", "lm_a", (), "unsupported", expected="abstain"),
    ]
    baseline = [
        RankingOutcome("q1", ("c1",), ("lm_a",), (1.0,), 1.0, False),
        RankingOutcome("q2", ("x",), ("lm_a",), (0.1,), 1.0, False),
        RankingOutcome("q3", ("c3",), ("lm_a",), (1.0,), 1.0, False),
        RankingOutcome("q4", (), (), (), 1.0, True),
    ]
    candidate = [
        RankingOutcome("q1", ("c1",), ("lm_a",), (1.0,), 1.0, False),
        RankingOutcome("q2", ("c2",), ("lm_a",), (1.0,), 1.0, False),
        RankingOutcome("q3", ("y",), ("lm_a",), (0.1,), 1.0, False),
        RankingOutcome("q4", ("c9",), ("lm_a",), (0.9,), 1.0, False),
    ]
    paired = paired_comparison(questions, baseline, candidate, k=5)
    assert paired["paired_questions"] == 3
    assert (paired["recall@5_wins"], paired["recall@5_losses"], paired["recall@5_ties"]) == (1, 1, 1)
    assert paired["recall@5_difference"]["mean"] == 0.0 and paired["mrr_difference"]["n"] == 3


def test_predicted_outcomes_with_suffixed_ids_map_back_to_their_question() -> None:
    questions = [EvalQuestion("q1", "a", "lm_a", ("c1",), "identity")]
    outcomes = [
        RankingOutcome("q1#0", ("c1",), ("lm_a",), (0.9,), 1.0, False),
        RankingOutcome("q1#1", (), (), (), 0.0, True, extra={"unknown": True}),
    ]
    summary = summarize_outcomes(questions, outcomes, k=5)
    assert summary["recall@5"] == {"mean": 0.5, "ci95": summary["recall@5"]["ci95"], "n": 2}
    assert summary["false_abstentions"] == {"count": 1, "of": 2}
