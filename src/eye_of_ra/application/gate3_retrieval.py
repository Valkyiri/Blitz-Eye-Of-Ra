"""Gate 3, text retrieval stage: AC-7 with the oracle landmark and with the predicted landmark.

The two conditions are different measurements and are reported apart:

- **oracle** (and, for context, alias-detected and unfiltered): each question of the retrieval question set
  is searched with its gold landmark given. No image is involved, so this number does not depend on the
  evaluated image split; it is a property of the retriever and the (agent-authored, development) question
  set. Intervals resample questions.
- **predicted**: each known image of the evaluated split is paired with every answerable question of its
  true landmark, and the passages are retrieved for the landmark the recognizer *decided*. A rejected image
  retrieves nothing and counts as a miss; a misidentified image retrieves the other landmark's passages.
  This is the end-to-end number. Intervals resample photographer groups and questions together.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final

from eye_of_ra.application.gate3_recognition import Resampling, ratio
from eye_of_ra.application.retrieval_eval import run_questions
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.error_taxonomy import ErrorCategory, text_retrieval_errors
from eye_of_ra.domain.metrics import crossed_bootstrap_ratio
from eye_of_ra.domain.ports import TextRetriever
from eye_of_ra.domain.retrieval_metrics import (
    EXPECT_ANSWER,
    EvalQuestion,
    RankingOutcome,
    paired_comparison,
    recall_at_k,
    summarize_outcomes,
)

ORACLE_MODES: Final = ("oracle", "detected", "unfiltered")
QUESTION_BOOTSTRAP: Final = (
    "percentile bootstrap of the mean over questions, 1000 replicates, seed 20261109 "
    "(domain.retrieval_metrics.bootstrap_mean_ci)"
)


def retrieval_stage(
    questions: Sequence[EvalQuestion],
    retrievers: Mapping[str, TextRetriever],
    *,
    baseline: str,
    landmark_ids: Sequence[str],
    aliases: AliasTable | None,
    k: int,
    predictions: Sequence[tuple[str, str, str, str | None]],
    resampling: Resampling,
    max_examples: int,
) -> dict[str, Any]:
    """``predictions`` holds (image id, photographer group, true landmark, predicted landmark or ``None``)
    for every known image of the evaluated split. ``baseline`` names the retriever the others are compared
    with on the same questions."""
    answerable = [q for q in questions if q.expected == EXPECT_ANSWER and q.landmark_id is not None]
    report: dict[str, Any] = {
        "k": k,
        "questions": len(questions),
        "answerable_questions": len(answerable),
        "baseline": baseline,
        "question_interval_method": QUESTION_BOOTSTRAP,
        "retrievers": {},
    }
    outcomes: dict[tuple[str, str], list[RankingOutcome]] = {}
    for name, retriever in retrievers.items():
        block: dict[str, Any] = {"modes": {}}
        for mode in ORACLE_MODES:
            if mode == "detected" and aliases is None:
                continue
            ranked = run_questions(
                questions, retriever, mode=mode, landmark_ids=landmark_ids, aliases=aliases, k=k
            )
            outcomes[(name, mode)] = ranked
            block["modes"][mode] = summarize_outcomes(questions, ranked, k)
        block["oracle_misses"] = _misses(answerable, outcomes[(name, "oracle")], k, max_examples)
        block["predicted"] = _predicted(answerable, retriever, predictions, k, resampling)
        report["retrievers"][name] = block
    for name in retrievers:
        if name == baseline:
            continue
        report["retrievers"][name]["paired_with_baseline"] = {
            mode: paired_comparison(questions, outcomes[(baseline, mode)], outcomes[(name, mode)], k)
            for mode in ORACLE_MODES
            if (name, mode) in outcomes
        }
    return report


def _misses(
    answerable: Sequence[EvalQuestion], ranked: Sequence[RankingOutcome], k: int, limit: int
) -> dict[str, Any]:
    by_id = {outcome.question_id: outcome for outcome in ranked}
    missed = [
        question
        for question in answerable
        if ErrorCategory.POOR_TEXT_RETRIEVAL
        in text_retrieval_errors(
            question.gold_chunk_ids,
            by_id[question.question_id].ranked_chunk_ids,
            by_id[question.question_id].ranked_landmark_ids,
            str(question.landmark_id),
            k,
        )
    ]
    return {
        "count": len(missed),
        "of": len(answerable),
        "question_ids": [question.question_id for question in missed],
        "examples": [
            {
                "question_id": question.question_id,
                "landmark_id": question.landmark_id,
                "category": question.category,
                "question": question.question,
            }
            for question in missed[:limit]
        ],
    }


def _predicted(
    answerable: Sequence[EvalQuestion],
    retriever: TextRetriever,
    predictions: Sequence[tuple[str, str, str, str | None]],
    k: int,
    resampling: Resampling,
) -> dict[str, Any]:
    """Recall@k of the gold passage when the passages are retrieved for the predicted landmark. A search is
    a function of the question and the landmark only, so each (question, landmark) is searched once."""
    by_landmark: dict[str, list[EvalQuestion]] = {}
    for question in answerable:
        by_landmark.setdefault(str(question.landmark_id), []).append(question)
    searched: dict[tuple[str, str], float] = {}

    def hit(question: EvalQuestion, predicted: str) -> float:
        key = (question.question_id, predicted)
        if key not in searched:
            ranked = [item.chunk_id for item in retriever.search(question.question, [predicted], k)]
            searched[key] = recall_at_k(ranked, question.gold_chunk_ids, k)
        return searched[key]

    cells: dict[str, dict[str, tuple[float, float]]] = {}
    recognised_cells: dict[str, dict[str, tuple[float, float]]] = {}
    counts = {"pairs": 0, "hits": 0, "unknown": 0, "misidentified": 0, "recognised": 0, "recognised_hits": 0}
    for _image_id, group, truth, predicted in predictions:
        for question in by_landmark.get(truth, ()):
            value = hit(question, predicted) if predicted is not None else 0.0
            counts["pairs"] += 1
            counts["hits"] += int(value)
            counts["unknown"] += int(predicted is None)
            counts["misidentified"] += int(predicted is not None and predicted != truth)
            top, bottom = cells.setdefault(group, {}).get(question.question_id, (0.0, 0.0))
            cells[group][question.question_id] = (top + value, bottom + 1.0)
            if predicted == truth:
                counts["recognised"] += 1
                counts["recognised_hits"] += int(value)
                top, bottom = recognised_cells.setdefault(group, {}).get(question.question_id, (0.0, 0.0))
                recognised_cells[group][question.question_id] = (top + value, bottom + 1.0)
    return {
        "images": len(predictions),
        "images_unknown": sum(1 for *_rest, predicted in predictions if predicted is None),
        "images_misidentified": sum(
            1 for _id, _group, truth, predicted in predictions if predicted is not None and predicted != truth
        ),
        f"recall@{k}": ratio(
            counts["hits"],
            counts["pairs"],
            crossed_bootstrap_ratio(cells, resampling.seed, resampling.samples),
        ),
        f"recall@{k}_given_correct_identification": ratio(
            counts["recognised_hits"],
            counts["recognised"],
            crossed_bootstrap_ratio(recognised_cells, resampling.seed, resampling.samples),
        ),
        "pairs_lost_to_rejected_images": counts["unknown"],
        "pairs_with_passages_of_another_landmark": counts["misidentified"],
        "interval_method": (
            "percentile bootstrap resampling photographer groups and questions together "
            f"({resampling.samples} replicates, seed {resampling.seed})"
        ),
    }
