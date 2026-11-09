"""Use case: evaluate text retrieval on the question set (AC-7, FR-10, D-011).

Modes decide which landmark ids a query is allowed to search:

``oracle``      the question's gold landmark (AC-7 "with oracle landmark id");
``detected``    the landmarks whose aliases the question names, all landmarks when it names none;
``unfiltered``  every landmark (measures cross-landmark contamination without the filter);
``predicted``   the ids a recognizer predicted for images of the gold landmark (AC-7 "with predicted id");
                an ``Unknown`` prediction is an abstention.

A query abstains when nothing is returned or no returned passage reaches the partial-support threshold.
Provenance validity is checked for every returned passage against the corpus metadata.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from typing import Any, Final

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.corpus import CorpusChunk
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.ports import TextRetriever
from eye_of_ra.domain.queries import PARTIAL_SUPPORT, support_score
from eye_of_ra.domain.retrieval_metrics import (
    EXPECT_ABSTAIN,
    EvalQuestion,
    RankingOutcome,
    summarize_outcomes,
)
from eye_of_ra.domain.urls import normalize_url

MODES: Final = ("oracle", "detected", "unfiltered", "predicted")
SUPPORT_SWEEP: Final = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)


def run_questions(
    questions: Sequence[EvalQuestion],
    retriever: TextRetriever,
    *,
    mode: str,
    landmark_ids: Sequence[str],
    aliases: AliasTable | None = None,
    k: int = 5,
    predictions: Mapping[str, Sequence[str | None]] | None = None,
    support_threshold: float = PARTIAL_SUPPORT,
) -> list[RankingOutcome]:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; choose one of {', '.join(MODES)}")
    if mode == "detected" and aliases is None:
        raise ValueError("detected mode needs an alias table")
    if mode == "predicted" and predictions is None:
        raise ValueError("predicted mode needs predictions per gold landmark")
    outcomes: list[RankingOutcome] = []
    for question in questions:
        if mode == "predicted":
            if question.landmark_id is None:
                continue
            for index, predicted in enumerate((predictions or {}).get(question.landmark_id, ())):
                outcome_id = f"{question.question_id}#{index}"
                if predicted is None:
                    outcomes.append(RankingOutcome(outcome_id, (), (), (), 0.0, True, (), {"unknown": True}))
                else:
                    outcomes.append(
                        _search(question, retriever, [predicted], k, support_threshold, outcome_id)
                    )
            continue
        allowed = _allowed(question, mode, landmark_ids, aliases)
        outcomes.append(_search(question, retriever, allowed, k, support_threshold, question.question_id))
    return outcomes


def _allowed(
    question: EvalQuestion, mode: str, landmark_ids: Sequence[str], aliases: AliasTable | None
) -> list[str]:
    if mode == "oracle" and question.landmark_id is not None:
        return [question.landmark_id]
    if mode == "detected" and aliases is not None:
        detected = sorted(aliases.detect(question.question) & set(landmark_ids))
        if detected:
            return detected
    return list(landmark_ids)


def _search(
    question: EvalQuestion,
    retriever: TextRetriever,
    allowed: Sequence[str],
    k: int,
    support_threshold: float,
    outcome_id: str,
) -> RankingOutcome:
    started = time.perf_counter()
    hits = retriever.search(question.question, allowed, k)
    latency_ms = (time.perf_counter() - started) * 1000
    supports = tuple(support_score(question.question, hit.text) for hit in hits)
    abstained = not hits or max(supports) < support_threshold
    return RankingOutcome(
        question_id=outcome_id,
        ranked_chunk_ids=tuple(hit.chunk_id for hit in hits),
        ranked_landmark_ids=tuple(hit.landmark_id for hit in hits),
        supports=supports,
        latency_ms=latency_ms,
        abstained=abstained,
        filter_landmark_ids=tuple(allowed),
    )


def provenance_report(
    outcomes: Sequence[RankingOutcome],
    chunks_by_id: Mapping[str, CorpusChunk],
    documents_by_id: Mapping[str, Mapping[str, Any]],
    license_table: LicenseTable | None = None,
) -> dict[str, Any]:
    """Every returned passage must resolve to a corpus chunk whose document is recorded with a revision and a
    valid permalink, whose license is admissible and whose attribution text is present."""
    table = license_table or LicenseTable()
    checked = 0
    failures: list[dict[str, str]] = []
    for outcome in outcomes:
        for chunk_id in outcome.ranked_chunk_ids:
            checked += 1
            chunk = chunks_by_id.get(chunk_id)
            if chunk is None:
                failures.append({"chunk_id": chunk_id, "reason": "chunk id not in corpus"})
                continue
            document = documents_by_id.get(chunk.doc_id)
            if document is None:
                failures.append(
                    {"chunk_id": chunk_id, "reason": f"document {chunk.doc_id} not in corpus.json"}
                )
                continue
            if not document.get("revision_id"):
                failures.append({"chunk_id": chunk_id, "reason": "document has no revision id"})
            try:
                normalize_url(chunk.source_url)
            except ValueError:
                failures.append({"chunk_id": chunk_id, "reason": "invalid source url"})
            if not table.classify(chunk.license).admissible:
                failures.append({"chunk_id": chunk_id, "reason": f"license {chunk.license} not admissible"})
            if not chunk.attribution_text.strip():
                failures.append({"chunk_id": chunk_id, "reason": "missing attribution"})
    return {
        "passages_checked": checked,
        "failures": failures,
        "valid_fraction": 1.0
        if checked and not failures
        else (0.0 if not checked else 1 - len(failures) / checked),
    }


def evaluate_method(
    name: str,
    mode: str,
    questions: Sequence[EvalQuestion],
    outcomes: Sequence[RankingOutcome],
    k: int,
    chunks_by_id: Mapping[str, CorpusChunk],
    documents_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    summary = summarize_outcomes(questions, outcomes, k)
    summary["method"] = name
    summary["mode"] = mode
    summary["provenance"] = provenance_report(outcomes, chunks_by_id, documents_by_id)
    summary["abstain_question_ids_not_abstained"] = sorted(
        outcome.question_id
        for outcome in outcomes
        if not outcome.abstained and _question(questions, outcome.question_id).expected == EXPECT_ABSTAIN
    )
    summary["abstention_sweep"] = abstention_sweep(questions, outcomes)
    summary["missed_question_ids"] = sorted(
        outcome.question_id
        for outcome in outcomes
        if (question := _question(questions, outcome.question_id)).expected != EXPECT_ABSTAIN
        and not set(question.gold_chunk_ids) & set(outcome.ranked_chunk_ids[:k])
    )
    return summary


def abstention_sweep(
    questions: Sequence[EvalQuestion],
    outcomes: Sequence[RankingOutcome],
    thresholds: Sequence[float] = SUPPORT_SWEEP,
) -> dict[str, dict[str, Any]]:
    """False abstentions (answerable questions whose best support falls below the threshold) and true
    abstentions (abstain questions below it) for each candidate support threshold: the risk-coverage view
    of the abstention rule."""
    sweep: dict[str, dict[str, Any]] = {}
    for threshold in thresholds:
        false_count = answerable = true_count = abstain = 0
        for outcome in outcomes:
            best = max(outcome.supports) if outcome.supports else 0.0
            below = best < threshold
            if _question(questions, outcome.question_id).expected == EXPECT_ABSTAIN:
                abstain += 1
                true_count += int(below)
            else:
                answerable += 1
                false_count += int(below)
        sweep[f"{threshold:.1f}"] = {
            "false_abstentions": {"count": false_count, "of": answerable},
            "true_abstentions": {"count": true_count, "of": abstain},
        }
    return sweep


def _question(questions: Sequence[EvalQuestion], outcome_id: str) -> EvalQuestion:
    base = outcome_id.split("#", 1)[0]
    for question in questions:
        if question.question_id == base:
            return question
    raise KeyError(outcome_id)
