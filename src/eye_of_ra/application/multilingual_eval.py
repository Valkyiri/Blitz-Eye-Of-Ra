"""Use case: development evaluation of questions in four languages (tourism product T2).

Three parts, every result reported per language and never pooled:

- **reading**: each development case is read by the interpreter and compared with its expected reading.
- **answers**: each case is answered as the service answers it (``answer_interpreted``), under one fixed,
  correctly identified validation photograph of its landmark. A grouped question is compared with the English
  question of its group (same answer status, same cited evidence, same statements) and with the English form
  it was read as (which must be identical: the same pipeline answers both). Every case is checked for
  statements that are not English source quotations, citation problems, and answers given where the question
  was not understood, was ambiguous or named another landmark.
- **unknown**: every development photograph (``val`` and ``calib``) is asked one question in each language; an
  answer given for a photograph that was not identified, or a landmark named in one, is counted.

The cases are development fixtures written by the agent that built the interpreter; the numbers describe
behaviour on them, not how well real visitors' questions are understood.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Final

from eye_of_ra.application.multilingual import answer_interpreted
from eye_of_ra.application.pipeline import PipelineResult
from eye_of_ra.domain.answers import AnswerStatus, ClaimKind
from eye_of_ra.domain.locales import Locale
from eye_of_ra.domain.question_cases import SUPPORTED, QuestionCase, mismatches
from eye_of_ra.domain.question_language import InterpretationStatus, QuestionInterpreter
from eye_of_ra.domain.recognition import Identified

Runner = Callable[[str | None], PipelineResult]
"""Answers one question (``None``: an overview) about one photograph."""
ANSWERED: Final = frozenset({AnswerStatus.ANSWERED, AnswerStatus.QUALIFIED})
REFUSED_READINGS: Final = frozenset({InterpretationStatus.NOT_UNDERSTOOD, InterpretationStatus.AMBIGUOUS})


def _locales(cases: Iterable[QuestionCase]) -> list[Locale]:
    present = {case.locale for case in cases}
    return [locale for locale in Locale if locale in present]


def evaluate_reading(interpreter: QuestionInterpreter, cases: Sequence[QuestionCase]) -> dict[str, Any]:
    report: dict[str, Any] = {}
    for locale in _locales(cases):
        rows = [case for case in cases if case.locale is locale]
        wrong = [(case, mismatches(case, interpreter.interpret(case.question, locale))) for case in rows]
        categories: dict[str, dict[str, int]] = {}
        for case, fields in wrong:
            entry = categories.setdefault(case.category, {"cases": 0, "as_expected": 0})
            entry["cases"] += 1
            entry["as_expected"] += not fields
        report[locale.value] = {
            "cases": len(rows),
            "as_expected": sum(not fields for _case, fields in wrong),
            "by_category": dict(sorted(categories.items())),
            "mismatches": [
                {"case_id": case.case_id, "fields": list(fields)} for case, fields in wrong if fields
            ],
        }
    return report


def signature(result: PipelineResult) -> dict[str, Any]:
    """What an answer says and cites, comparable between languages."""
    answer = result.answer
    return {
        "status": answer.status.value,
        "abstained": answer.abstained,
        "sentences": list(answer.sentences),
        "cited": sorted({citation.evidence_id for citation in answer.citations}),
        "text_evidence": [item.chunk_id for item in result.pack.text],
        "notices": sorted(answer.notice_codes),
    }


def _non_english_statements(result: PipelineResult) -> int:
    """Quoted statements whose cited passage is not English (none can be: nothing is translated)."""
    language = {item.chunk_id: item.lang for item in result.pack.text}
    labels = result.answer.labels
    count = 0
    for claim in result.answer.claims:
        if claim.kind is not ClaimKind.SOURCE_STATEMENT:
            continue
        evidence = [labels.get(label) for label in claim.labels]
        count += any(language.get(item or "", "en") != "en" for item in evidence)
    return count


def evaluate_answers(
    interpreter: QuestionInterpreter,
    cases: Sequence[QuestionCase],
    runner_for: Callable[[str], Runner | None],
) -> dict[str, Any]:
    """``runner_for`` gives the runner of a landmark's fixed photograph (``None``: no such photograph)."""
    english: dict[str, dict[str, Any]] = {}
    rows: dict[Locale, list[dict[str, Any]]] = {locale: [] for locale in _locales(cases)}
    skipped: list[str] = []
    for case in sorted(cases, key=lambda item: (not item.english, item.case_id)):
        run = runner_for(case.landmark_id)
        if run is None:
            skipped.append(case.case_id)
            continue
        reading = interpreter.interpret(case.question, case.locale)
        result = answer_interpreted(run, reading)
        found = signature(result)
        row: dict[str, Any] = {
            "case_id": case.case_id,
            "category": case.category,
            "reading": reading.status.value,
            "status": found["status"],
            "answered": result.answer.status in ANSWERED and not result.answer.abstained,
            "statements": len(result.answer.source_claims()),
            "non_english_statements": _non_english_statements(result),
            "citation_issues": len(result.verification),
            "identified": isinstance(result.decision, Identified),
        }
        if case.english and case.group_id is not None:
            english[case.group_id] = found
            # with locale en the question goes to the pipeline exactly as asked: the answer equals the direct
            # call of the pipeline (that the pipeline itself is unchanged is shown by the English tests)
            row["english_as_asked"] = signature(run(case.question)) == found
        if not case.english and case.group_id is not None and case.group_id in english:
            reference = english[case.group_id]
            row["same_status_as_english"] = found["status"] == reference["status"]
            row["same_citations_as_english"] = found["cited"] == reference["cited"]
            row["same_statements_as_english"] = found["sentences"] == reference["sentences"]
        if reading.usable and not case.english:
            # the answer of the English form the question was read as: identical by construction
            row["same_as_english_form"] = signature(run(reading.query)) == found
        if reading.status in REFUSED_READINGS:
            row["refused_cleanly"] = (
                result.answer.abstained and not result.pack.text and not row["statements"]
            )
        if case.category == "wrong_landmark":
            row["quoted_about_other"] = row["statements"]
        rows[case.locale].append(row)
    return {
        "per_language": {locale.value: _answer_summary(items) for locale, items in rows.items()},
        "skipped_cases": skipped,
    }


def _rate(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, int]:
    present = [row[key] for row in rows if key in row]
    return {"cases": len(present), "true": sum(bool(value) for value in present)}


def _answer_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    supported = [row for row in rows if row["category"] == SUPPORTED]
    return {
        "cases": len(rows),
        "supported_cases": len(supported),
        "supported_answered": sum(row["answered"] for row in supported),
        "statuses": dict(sorted(Counter(row["status"] for row in rows).items())),
        "readings": dict(sorted(Counter(row["reading"] for row in rows).items())),
        "same_status_as_english": _rate(rows, "same_status_as_english"),
        "same_citations_as_english": _rate(rows, "same_citations_as_english"),
        "same_statements_as_english": _rate(rows, "same_statements_as_english"),
        "same_as_english_form": _rate(rows, "same_as_english_form"),
        "english_as_asked": _rate(rows, "english_as_asked"),
        "refused_cleanly": _rate(rows, "refused_cleanly"),
        "answers_about_another_landmark": sum(int(row.get("quoted_about_other", 0)) for row in rows),
        "non_english_statements": sum(row["non_english_statements"] for row in rows),
        "citation_issues": sum(row["citation_issues"] for row in rows),
        "differences_from_english": [
            row["case_id"]
            for row in rows
            if row.get("same_status_as_english") is False or row.get("same_citations_as_english") is False
        ],
    }


def evaluate_unknown(
    interpreter: QuestionInterpreter,
    questions: Mapping[Locale, str],
    runners: Sequence[Runner],
    landmark_names: Sequence[str],
) -> dict[str, Any]:
    """Every photograph asked one question per language: answers for photographs that were not identified."""
    report: dict[str, Any] = {}
    for locale, question in questions.items():
        reading = interpreter.interpret(question, locale)
        unknown = answered = named = 0
        for run in runners:
            result = answer_interpreted(run, reading)
            if isinstance(result.decision, Identified):
                continue
            unknown += 1
            text = result.answer.full_text
            answered += (not result.answer.abstained) or bool(result.answer.sentences)
            named += any(name and name in text for name in landmark_names)
        report[locale.value] = {
            "question_reading": reading.status.value,
            "photographs": len(runners),
            "not_identified": unknown,
            "answered_when_not_identified": answered,
            "landmark_named_when_not_identified": named,
        }
    return report


def unknown_questions(cases: Sequence[QuestionCase], group_id: str) -> dict[Locale, str]:
    """The questions of one group, by language (the question every photograph is asked)."""
    found = {case.locale: case.question for case in cases if case.group_id == group_id and case.question}
    return {locale: question for locale, question in found.items() if question is not None}
