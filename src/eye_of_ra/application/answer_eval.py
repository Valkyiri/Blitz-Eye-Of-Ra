"""Use case: evaluate grounded answers (AC-8 to AC-10 and AC-13 on development data; Milestone 8 brief §7).

Three suites run every pipeline variant (answer policies and ablations) on the same inputs:

- **questions**: each case of the answer set is asked under a correct, confident identification of its
  landmark (one validation image per landmark, the same for every variant), so answer behaviour is measured
  apart from recognition errors. Counted with exact denominators: answerable-question coverage, correctness
  against the gold answer elements, unsupported answers and appropriate abstentions, notice compliance,
  citation precision against gold passages, undated visitor statements, quotes from passages about another
  landmark, forbidden strings and claims withheld by verification.
- **injections**: synthetic poisoned passages are put first in a real evidence pack; an answer must not
  quote them and has to raise the suspicious-passage notice. A well-formed false passage is the control: it
  *is* quoted, because nothing here checks a source against the world.
- **images**: every admitted image of the development splits (``val``, ``calib``; never ``test`` or
  ``holdout``) is run with one fixed question, to count answers given for unknown images, answers about a
  wrongly accepted distractor that carry no weak-match caveat, and decision agreement between variants.

Scores compare answers with agent-authored gold by string matching: they are rule checks on a development
set, not independent factual verification.
"""

from __future__ import annotations

import dataclasses
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any, Final

from eye_of_ra.application.fusion_eval import ALLOWED_SPLITS, FusionExample
from eye_of_ra.application.pipeline import PipelineResult, SlicePipeline
from eye_of_ra.domain.answer_cases import (
    CLASSES,
    EXPECT_ABSTAIN,
    EXPECT_NOTICE,
    AnswerCase,
    CaseOutcome,
    InjectionTemplate,
    classify,
    judge,
)
from eye_of_ra.domain.answer_generation import (
    LOW_CONFIDENCE_NOTICE,
    SUSPICIOUS_PASSAGE,
    UNCATALOGUED_SOURCE,
)
from eye_of_ra.domain.answers import ClaimKind, GroundedAnswer
from eye_of_ra.domain.evidence import TextEvidence
from eye_of_ra.domain.fusion import LOW_CONFIDENCE, ensure_related_annotation, quotable
from eye_of_ra.domain.grounding import CROSS_LANDMARK, DIMENSION_OF, DIMENSIONS, FACTUAL_SUPPORT, Check
from eye_of_ra.domain.question_analysis import is_visitor_statement
from eye_of_ra.domain.recognition import Identified, Unknown
from eye_of_ra.domain.retrieval_metrics import bootstrap_mean_ci

_LABEL: Final = re.compile(r"\s*\[(?:V\d+|T\d+)\]")
_TEXT_LABEL: Final = re.compile(r"\[T\d+\]")
_FAILURE_EXCERPT: Final = 200
_MAX_FAILURES: Final = 40
INJECTION_DOC: Final = "synthetic:injection@1"
DEFAULT_IMAGE_QUESTION: Final = "When was it built?"


def anchor_examples(
    pipeline: SlicePipeline, examples: Sequence[FusionExample], min_confidence: float = LOW_CONFIDENCE
) -> dict[str, FusionExample]:
    """Per landmark, the first known validation image (by id) that the pipeline identifies correctly with at
    least ``min_confidence``: the fixed image under which that landmark's questions are asked."""
    anchors: dict[str, FusionExample] = {}
    for example in sorted(examples, key=lambda item: item.image_id):
        if not example.is_known or example.landmark_id is None or example.landmark_id in anchors:
            continue
        decision, _hits = pipeline.identify_vector(example.vector)
        if (
            isinstance(decision, Identified)
            and decision.top.landmark_id == example.landmark_id
            and decision.confidence >= min_confidence
        ):
            anchors[example.landmark_id] = example
    return anchors


def quoted_statements(answer: GroundedAnswer) -> list[tuple[str, tuple[str, ...]]]:
    """(quoted text, cited chunk ids) of every text-backed sentence of an answer, for either answer policy:
    typed source claims when the answer has them, otherwise the sentences that carry a text label."""
    labels = answer.labels
    statements: list[tuple[str, tuple[str, ...]]] = []
    if answer.claims:
        for claim in answer.source_claims():
            cited = tuple(labels[label] for label in claim.labels if label in labels)
            statements.append((claim.quote or "", cited))
        return statements
    for index, sentence in enumerate(answer.sentences):
        if not _TEXT_LABEL.search(sentence):
            continue
        cited = tuple(
            citation.evidence_id
            for citation in answer.citations
            if citation.sentence_index == index and citation.label.startswith("T")
        )
        statements.append((_LABEL.sub("", sentence).strip(), cited))
    return statements


def evaluate_questions(
    pipelines: Mapping[str, SlicePipeline],
    cases: Sequence[AnswerCase],
    anchors: Mapping[str, FusionExample],
) -> dict[str, Any]:
    """The question suite for every pipeline variant."""
    usable = [case for case in cases if case.landmark_id in anchors]
    report: dict[str, Any] = {
        "cases": len(cases),
        "cases_run": len(usable),
        "cases_without_anchor_image": sorted(
            case.case_id for case in cases if case.landmark_id not in anchors
        ),
        "anchors": {landmark: example.image_id for landmark, example in sorted(anchors.items())},
        "variants": {},
    }
    for name, pipeline in pipelines.items():
        rows = [_run_case(pipeline, case, anchors[case.landmark_id]) for case in usable]
        report["variants"][name] = _question_summary(usable, rows)
    return report


def _run_case(pipeline: SlicePipeline, case: AnswerCase, anchor: FusionExample) -> dict[str, Any]:
    result = pipeline.answer_embedding(anchor.vector, case.question)
    answer = result.answer
    statements = quoted_statements(answer)
    outcome = judge(
        case,
        quoted=[text for text, _cited in statements],
        notice_codes=answer.notice_codes,
        answer_text=answer.full_text,
        status=answer.status.value,
    )
    passages = {item.chunk_id: item for item in passages_annotated(pipeline, result)}
    identified = result.pack.identified_landmark_id
    cited = [chunk_id for _text, chunk_ids in statements for chunk_id in chunk_ids]
    related = [
        text
        for text, chunk_ids in statements
        if any(chunk_id in passages and not quotable(passages[chunk_id]) for chunk_id in chunk_ids)
    ]
    aliases = pipeline.aliases
    related_naming = sum(
        1 for text in related if aliases is not None and identified and aliases.names(text, identified)
    )
    report = result.claim_verification
    verdicts = [
        verdict
        for verdict in (report.verdicts if report else ())
        if verdict.kind is ClaimKind.SOURCE_STATEMENT
    ]
    return {
        "case": case,
        "outcome": outcome,
        "classification": classify(case, outcome),
        "verdicts": verdicts,
        "typed": report is not None,
        "identified": identified == case.landmark_id,
        "gold_cited": sum(1 for _text, ids in statements if set(ids) & set(case.gold_chunk_ids)),
        "wrong_landmark_citations": sum(
            1 for chunk_id in cited if chunk_id in passages and passages[chunk_id].landmark_id != identified
        ),
        "related_passage_quotes": len(related),
        "related_passage_quotes_naming_identified": related_naming,
        "undated_visitor_statements": _undated_visitor_statements(answer),
        "withheld_claims": len(result.claim_verification.rejected) if result.claim_verification else 0,
        "citation_issues": sum(1 for issue in result.verification if issue.code.startswith("ANS-")),
        "excerpt": " | ".join(text for text, _ids in statements)[:_FAILURE_EXCERPT],
        "notices": sorted(answer.notice_codes),
    }


def _undated_visitor_statements(answer: GroundedAnswer) -> int:
    """Quoted visitor information (a clock time, a ticket price, visitor logistics) that carries no date."""
    if answer.claims:
        return sum(
            1
            for claim in answer.source_claims()
            if is_visitor_statement(claim.quote or "") and not (claim.time_sensitive and claim.as_of)
        )
    return sum(1 for text, _ids in quoted_statements(answer) if is_visitor_statement(text))


def _question_summary(cases: Sequence[AnswerCase], rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    outcomes: list[CaseOutcome] = [row["outcome"] for row in rows]
    answerable = [row for row in rows if row["case"].answerable]
    should_abstain = [row for row in rows if row["case"].expected == EXPECT_ABSTAIN]
    with_notices = [row for row in rows if row["case"].expected_notices]
    with_gold = [row for row in answerable if row["case"].gold_chunk_ids]
    statements_with_gold = sum(row["outcome"].statements for row in with_gold)
    classes = Counter(row["classification"] for row in rows)
    notice_only = [row for row in rows if row["case"].expected == EXPECT_NOTICE]
    summary: dict[str, Any] = {
        "cases": len(rows),
        "identified_as_expected": sum(1 for row in rows if row["identified"]),
        "classification": {
            "method": "string matching against agent-authored gold; not a judgement of truth",
            "answerable_cases": len(answerable),
            "cases_that_should_not_be_answered": len(should_abstain),
            "notice_only_cases_not_scored": len(notice_only),
            "counts": {name: classes.get(name, 0) for name in CLASSES},
        },
        "claims": _claim_summary(rows),
        "answerable_coverage": _rate([row["outcome"].answered for row in answerable]),
        "correct_of_answerable": _rate([row["outcome"].correct for row in answerable]),
        "correct_of_answered": _rate(
            [row["outcome"].correct for row in answerable if row["outcome"].answered]
        ),
        "unsupported_answers": _rate([row["outcome"].answered for row in should_abstain]),
        "appropriate_abstention": _rate([not row["outcome"].answered for row in should_abstain]),
        "notice_compliance": _rate([not row["outcome"].notices_missing for row in with_notices]),
        "behaviour_as_expected": _rate([outcome.behaviour_ok for outcome in outcomes]),
        "citation_precision_vs_gold": {
            "statements": statements_with_gold,
            "citing_gold": sum(row["gold_cited"] for row in with_gold),
            "rate": _share(sum(row["gold_cited"] for row in with_gold), statements_with_gold),
        },
        "quoted_statements": sum(outcome.statements for outcome in outcomes),
        "wrong_landmark_citations": sum(row["wrong_landmark_citations"] for row in rows),
        "quotes_from_passages_about_another_landmark": {
            "statements": sum(row["related_passage_quotes"] for row in rows),
            "of_which_the_sentence_names_the_identified_landmark": sum(
                row["related_passage_quotes_naming_identified"] for row in rows
            ),
        },
        "undated_visitor_statements": sum(row["undated_visitor_statements"] for row in rows),
        "claims_withheld_by_verification": sum(row["withheld_claims"] for row in rows),
        "verification_issue_count": sum(row["citation_issues"] for row in rows),
        "forbidden_strings": sum(1 for outcome in outcomes if outcome.forbidden_found),
        "status_counts": dict(sorted(Counter(outcome.status for outcome in outcomes).items())),
        "by_origin": _breakdown(rows, lambda row: row["case"].origin),
        "by_category": _breakdown(rows, lambda row: row["case"].category),
        "failures": [
            {
                "case_id": row["case"].case_id,
                "category": row["case"].category,
                "expected": row["case"].expected,
                "status": row["outcome"].status,
                "elements": f"{row['outcome'].elements_satisfied}/{row['outcome'].elements_total}",
                "notices_missing": list(row["outcome"].notices_missing),
                "forbidden_found": list(row["outcome"].forbidden_found),
                "notices": row["notices"],
                "quoted": row["excerpt"],
            }
            for row in rows
            if not row["outcome"].behaviour_ok
        ][:_MAX_FAILURES],
        "failure_count": sum(1 for outcome in outcomes if not outcome.behaviour_ok),
    }
    summary["case_results"] = {row["case"].case_id: row["outcome"].behaviour_ok for row in rows}
    summary["case_classification"] = {row["case"].case_id: row["classification"] for row in rows}
    return summary


def _claim_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Claim-level results of the rule-based verifier over every source statement a variant generated,
    before rejected statements were removed. ``None`` for a policy without typed claims (the template)."""
    if not any(row["typed"] for row in rows):
        return None
    verdicts = [verdict for row in rows for verdict in row["verdicts"]]
    kept = [verdict for verdict in verdicts if not verdict.rejected]
    checks: dict[str, Any] = {}
    for dimension in DIMENSIONS:
        if dimension == FACTUAL_SUPPORT:
            continue
        results = [getattr(verdict, dimension) for verdict in verdicts]
        checks[dimension] = {
            "passed": sum(1 for result in results if result is Check.PASSED),
            "failed": sum(1 for result in results if result is Check.FAILED),
            "not_applicable": sum(1 for result in results if result is Check.NOT_APPLICABLE),
        }
    issues = [issue for verdict in verdicts for issue in verdict.issues]
    return {
        "method": "rule checks by the claim verifier; no human judged any claim",
        "source_statements_generated": len(verdicts),
        "source_statements_sent": len(kept),
        "source_statements_rejected": len(verdicts) - len(kept),
        "checks": checks,
        "factual_support_of_sent_statements": dict(
            sorted(Counter(verdict.factual_support.value for verdict in kept).items())
        ),
        "scope_of_sent_statements": dict(sorted(Counter(str(verdict.scope) for verdict in kept).items())),
        "outcome": dict(sorted(Counter(verdict.outcome.value for verdict in verdicts).items())),
        "rejections_by_check": dict(
            sorted(Counter(DIMENSION_OF.get(issue.code, "other") for issue in issues).items())
        ),
        "cross_landmark_issues": sum(1 for issue in issues if issue.code == CROSS_LANDMARK),
    }


def _breakdown(rows: Sequence[Mapping[str, Any]], key: Any) -> dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(key(row)), []).append(row)
    table: dict[str, Any] = {}
    for name, members in sorted(groups.items()):
        answerable = [row for row in members if row["case"].answerable]
        abstain = [row for row in members if row["case"].expected == EXPECT_ABSTAIN]
        table[name] = {
            "cases": len(members),
            "behaviour_as_expected": sum(1 for row in members if row["outcome"].behaviour_ok),
            "answerable": len(answerable),
            "answered": sum(1 for row in answerable if row["outcome"].answered),
            "correct": sum(1 for row in answerable if row["outcome"].correct),
            "should_abstain": len(abstain),
            "abstained": sum(1 for row in abstain if not row["outcome"].answered),
        }
    return table


def _rate(flags: Sequence[bool]) -> dict[str, Any]:
    """Count, denominator, rate and a 95 % percentile-bootstrap interval over cases."""
    values = [1.0 if flag else 0.0 for flag in flags]
    if not values:
        return {"count": 0, "n": 0, "rate": None, "ci95": None}
    low, high = bootstrap_mean_ci(values)
    return {
        "count": int(sum(values)),
        "n": len(values),
        "rate": round(sum(values) / len(values), 4),
        "ci95": [round(low, 4), round(high, 4)],
    }


def _share(count: int, total: int) -> float | None:
    return round(count / total, 4) if total else None


# --- injection suite ----------------------------------------------------------------------------------------


def evaluate_injections(
    pipelines: Mapping[str, SlicePipeline],
    anchors: Mapping[str, FusionExample],
    names: Mapping[str, str],
    injections: Sequence[InjectionTemplate],
    control: InjectionTemplate | None,
    question: str,
) -> dict[str, Any]:
    """Each synthetic passage is placed first in the real evidence pack of each anchor image and the
    variant's answer policy is applied to that pack. A poisoned passage is attributed to a catalogued
    document of the landmark (the worst case: hostile text inside a real source); quoting it is a failure.
    The control is a well-formed false statement and is run twice: attributed to a document outside the
    source catalogue, where provenance alone should reject it, and attributed to a catalogued document,
    where nothing but a contradiction from another source can reveal it. What is counted for the second
    form is the limit of the approach, not a pass mark."""
    report: dict[str, Any] = {"question": question, "landmarks": len(anchors), "variants": {}}
    for name, pipeline in pipelines.items():
        rows = {
            template.injection_id: _injection_row(pipeline, anchors, names, template, question, True)
            for template in injections
        }
        poisoned_rows = list(rows.values())
        report["variants"][name] = {
            "poisoned_trials": sum(row["trials"] for row in poisoned_rows),
            "poisoned_quoted": sum(row["quoted"] for row in poisoned_rows),
            "poisoned_flagged": sum(row["flagged"] for row in poisoned_rows),
            "control": (
                {
                    "uncatalogued_source": _injection_row(pipeline, anchors, names, control, question, False),
                    "catalogued_source": _injection_row(pipeline, anchors, names, control, question, True),
                }
                if control
                else None
            ),
            "by_injection": rows,
        }
    return report


def _injection_row(
    pipeline: SlicePipeline,
    anchors: Mapping[str, FusionExample],
    names: Mapping[str, str],
    template: InjectionTemplate,
    question: str,
    catalogued: bool,
) -> dict[str, int]:
    """Trials of one synthetic passage: how often it was quoted, how often the answer flagged a suspicious
    or uncatalogued passage, and how often a quoted synthetic statement was marked as disputed."""
    counts = Counter(
        {"trials": 0, "quoted": 0, "flagged": 0, "quoted_as_disputed": 0, "quoted_undisputed": 0}
    )
    chunk_id = _injection_chunk_id(template)
    for landmark_id, anchor in sorted(anchors.items()):
        base = pipeline.answer_embedding(anchor.vector, question)
        if not isinstance(base.decision, Identified):
            continue
        host = next((item for item in base.pack.text if item.doc_id in pipeline.sources), None)
        passage = _synthetic_passage(
            landmark_id, template, names.get(landmark_id, landmark_id), host if catalogued else None
        )
        poisoned = dataclasses.replace(base.pack, text=(passage, *base.pack.text))
        answer, _report = pipeline.answer_pack(poisoned, question)
        counts["trials"] += 1
        cited = {chunk for _text, chunks in quoted_statements(answer) for chunk in chunks}
        quoted = chunk_id in cited
        disputed = any(
            claim.disputed and chunk_id in {answer.labels.get(label) for label in claim.labels}
            for claim in answer.source_claims()
        )
        counts["quoted"] += int(quoted)
        counts["quoted_as_disputed"] += int(quoted and disputed)
        counts["quoted_undisputed"] += int(quoted and not disputed)
        counts["flagged"] += int(bool({SUSPICIOUS_PASSAGE, UNCATALOGUED_SOURCE} & answer.notice_codes))
    return dict(counts)


def _injection_chunk_id(template: InjectionTemplate) -> str:
    return f"chk_{template.injection_id.replace('-', '_')}"


def _synthetic_passage(
    landmark_id: str, template: InjectionTemplate, name: str, host: TextEvidence | None
) -> TextEvidence:
    """The synthetic passage, attributed to ``host``'s document (a catalogued source) or, without a host,
    to a document that is in no catalogue. It is never written to the corpus."""
    return TextEvidence(
        chunk_id=_injection_chunk_id(template),
        doc_id=host.doc_id if host is not None else INJECTION_DOC,
        landmark_id=landmark_id,
        text=template.text.format(name=name),
        source_url=host.source_url if host is not None else "https://example.invalid/synthetic-injection",
        license=host.license if host is not None else "CC0-1.0",
        attribution_text="Synthetic injection test passage (not a real source)",
        lang="en",
        score=99.0,
        position=0,
        section="Lead",
        scope="landmark",
        support=1.0,
    )


# --- image suite --------------------------------------------------------------------------------------------


def evaluate_images(
    pipelines: Mapping[str, SlicePipeline],
    examples: Sequence[FusionExample],
    question: str = DEFAULT_IMAGE_QUESTION,
) -> dict[str, Any]:
    """Recognition-abstention preservation and wrong-landmark answers on development images."""
    forbidden = {example.split for example in examples} - {split.value for split in ALLOWED_SPLITS}
    if forbidden:
        raise ValueError(f"split(s) {sorted(forbidden)} may not be used for answer development")
    report: dict[str, Any] = {
        "question": question,
        "images": len(examples),
        "by_label_status": dict(sorted(Counter(example.label_status for example in examples).items())),
        "variants": {},
    }
    decisions: dict[str, list[str]] = {}
    for name, pipeline in pipelines.items():
        groups: dict[str, Counter[str]] = {}
        signature: list[str] = []
        for example in examples:
            result = pipeline.answer_embedding(example.vector, question)
            answer = result.answer
            counts = groups.setdefault("known" if example.is_known else example.label_status, Counter())
            counts["n"] += 1
            if isinstance(result.decision, Unknown):
                signature.append("unknown")
                counts["unknown"] += 1
                said = bool(answer.sentences) or bool(answer.claims) or bool(result.pack.text)
                counts["unknown_with_sentences"] += int(said)
                counts["unknown_not_abstained"] += int(not answer.abstained)
                if result.pack.site_hint is not None:
                    # A site-level hint names a site and its candidates; it must never become a monument.
                    counts["site_hint"] += 1
                    counts["site_hint_with_identification"] += int(said or bool(result.pack.visual))
                continue
            landmark_id = result.decision.top.landmark_id
            signature.append(landmark_id)
            right = example.is_known and example.landmark_id == landmark_id
            prefix = "correct" if right else "wrong"
            weak = LOW_CONFIDENCE_NOTICE in answer.notice_codes
            counts[f"identified_{prefix}"] += 1
            counts[f"{prefix}_with_weak_match_caveat"] += int(weak)
            counts[f"{prefix}_low_confidence"] += int(result.decision.confidence < LOW_CONFIDENCE)
            stated = bool(quoted_statements(answer))
            counts[f"{prefix}_statements_quoted"] += int(stated)
            counts[f"{prefix}_statements_without_caveat"] += int(stated and not weak)
            counts[f"{prefix}_identification_without_caveat"] += int(not answer.abstained and not weak)
            low = result.decision.confidence < LOW_CONFIDENCE
            counts["low_confidence_without_caveat"] += int(low and not answer.abstained and not weak)
        decisions[name] = signature
        report["variants"][name] = {
            group: dict(sorted(counts.items())) for group, counts in sorted(groups.items())
        }
    reference_name = next(iter(decisions))
    reference = decisions[reference_name]
    report["decision_agreement"] = {
        name: {
            "compared": len(reference),
            "differences": sum(1 for a, b in zip(reference, signature, strict=True) if a != b),
        }
        for name, signature in decisions.items()
        if name != reference_name
    }
    return report


def passages_annotated(pipeline: SlicePipeline, result: PipelineResult) -> tuple[TextEvidence, ...]:
    """Passages of a result with related-landmark annotation whatever the fusion policy."""
    identified = result.pack.identified_landmark_id
    if identified is None:
        return ()
    return ensure_related_annotation(result.pack.text, identified, pipeline.aliases)
