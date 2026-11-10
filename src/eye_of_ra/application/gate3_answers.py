"""Gate 3, evidence and answer stages on the evaluated split: AC-6, AC-8, AC-9, AC-13 and the automatic
proxies of AC-10 to AC-12 and AC-14.

Two suites read images of the evaluated split:

- **images**: every image (known, near-OOD, far-OOD, ambiguous) is run once with a fixed question and once
  without one, per pipeline variant. Read from it: visual evidence Recall@k independent of the decision
  (AC-6), the composition of the supporting photographs, answers given for an unknown decision (AC-13),
  what is said about a wrongly accepted image, citation presence and validity (AC-8, AC-9), and whether
  variants agree on the decision.
- **end to end**: every known image is asked every case of the answer set that belongs to its true
  landmark. A recognition error is not corrected, so a rejected image yields an abstention and a
  misidentified one an answer about another landmark. Scores are string matches against agent-authored
  gold (``domain.answer_cases``): proxies, never a judgement of truth.

Intervals resample photographer groups; where questions vary as well, groups and questions are resampled
together (``domain.metrics.crossed_bootstrap_ratio``).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from statistics import mean
from typing import Any, Final

from eye_of_ra.application.answer_eval import passages_annotated, quoted_statements
from eye_of_ra.application.fusion_eval import FusionExample, near_duplicate_pairs
from eye_of_ra.application.gate3_recognition import Resampling, ratio, share
from eye_of_ra.application.pipeline import (
    CITATION_CHECK_FAILED,
    GENERATION_ERROR,
    PipelineResult,
    SlicePipeline,
)
from eye_of_ra.domain.answer_cases import (
    CLASSES,
    CORRECT,
    EXPECT_ABSTAIN,
    EXPECT_NOTICE,
    AnswerCase,
    classify,
    judge,
)
from eye_of_ra.domain.answer_generation import LOW_CONFIDENCE_NOTICE
from eye_of_ra.domain.answers import ClaimKind, GroundedAnswer
from eye_of_ra.domain.evidence import EvidencePack
from eye_of_ra.domain.fusion import LOW_CONFIDENCE
from eye_of_ra.domain.grounding import DIMENSIONS, FACTUAL_SUPPORT, Check
from eye_of_ra.domain.metrics import crossed_bootstrap_ratio
from eye_of_ra.domain.recognition import Identified
from eye_of_ra.domain.records import LabelStatus, RecordStage, Split
from eye_of_ra.domain.split_access import FrozenSplitGrant, require_access

type Row = Mapping[str, Any]
CLASS_CODES: Final = dict(zip(CLASSES, "CPIUAXN", strict=True))
"""One letter per answer class in the per-image strings of the end-to-end matrix: Correct, Partially
correct, Incorrect, Unsupported, correct Abstention, incorrect abstention (X), Not scored."""
_LABEL: Final = re.compile(r"\[(V\d+|T\d+)\]")
_EXCERPT: Final = 160
_DIGITS: Final = 4
EVALUATION_SPLITS: Final = frozenset({Split.VAL, Split.CALIB, Split.TEST})
_DISTRACTORS: Final = frozenset({LabelStatus.DISTRACTOR_NEAR.value, LabelStatus.DISTRACTOR_FAR.value})
"""Images that show no known landmark. An ambiguous view shows a known site and is not one of them."""


def evaluation_examples(
    records: Sequence[Mapping[str, Any]],
    vectors: Mapping[str, Sequence[float]],
    split: Split,
    landmark_ids: Sequence[str],
    access: FrozenSplitGrant | None = None,
) -> list[FusionExample]:
    """Admitted images of one evaluation split with their embeddings. The test split needs a grant; the
    holdout is refused whatever is passed. Known images are restricted to the evaluated landmarks."""
    require_access([split], access)
    if split not in EVALUATION_SPLITS:
        raise ValueError(f"split {split.value} is not an evaluation split")
    allowed = set(landmark_ids)
    examples: list[FusionExample] = []
    for record in records:
        if record.get("record_stage") != RecordStage.ADMITTED.value or record.get("split") != split.value:
            continue
        image_id = str(record["image_id"])
        vector = vectors.get(image_id)
        if vector is None:
            continue
        status = str(record.get("label_status"))
        landmark_id = record.get("landmark_id")
        if status == LabelStatus.PRIMARY.value and landmark_id not in allowed:
            continue
        examples.append(
            FusionExample(
                image_id=image_id,
                split=split.value,
                label_status=status,
                landmark_id=str(landmark_id) if landmark_id else None,
                site_id=str(record["site_id"]) if record.get("site_id") else None,
                source_group_id=str(record.get("source_group_id") or image_id),
                vector=tuple(float(value) for value in vector),
            )
        )
    return examples


def citation_counts(answer: GroundedAnswer, pack: EvidencePack) -> dict[str, int]:
    """AC-8 and AC-9 on an answer as delivered: its factual sentences and how many carry a citation, its
    citations and how many resolve to evidence of the returned pack."""
    labels = answer.labels
    evidence = pack.evidence_ids
    sentences = cited = citations = valid = 0
    if not answer.abstained:
        for sentence in answer.sentences:
            found = _LABEL.findall(sentence)
            sentences += 1
            cited += int(bool(found))
            citations += len(found)
            valid += sum(1 for label in found if labels.get(label) in evidence)
    return {
        "sentences": sentences,
        "cited_sentences": cited,
        "citations": citations,
        "valid_citations": valid,
    }


def _decision(result: PipelineResult) -> str:
    return result.decision.top.landmark_id if isinstance(result.decision, Identified) else "unknown"


def _withdrawn(result: PipelineResult) -> bool:
    """The pipeline replaced the answer by an abstention because the citation check failed. Read from the
    abstention itself: the issue list also carries the codes of single statements the verifier removed
    from an answer that was then delivered."""
    return result.answer.abstained and result.answer.abstain_reason == CITATION_CHECK_FAILED


def _failed_closed(result: PipelineResult) -> bool:
    """The answer is an abstention because generating or verifying it raised an error. Such an answer
    states nothing, but it is a defect and must not pass for an ordinary abstention."""
    return any(issue.code == GENERATION_ERROR for issue in result.verification)


def image_suite(
    pipelines: Mapping[str, SlicePipeline],
    examples: Sequence[FusionExample],
    *,
    question: str,
    k: int,
    gallery_vectors: Mapping[str, Sequence[float]],
    gallery_phash: Mapping[str, str | None],
    resampling: Resampling,
) -> dict[str, Any]:
    """Every image, with ``question`` and without one, per variant."""
    report: dict[str, Any] = {
        "question": question,
        "k": k,
        "images": len(examples),
        "by_label_status": dict(sorted(Counter(example.label_status for example in examples).items())),
        "variants": {},
    }
    signatures: dict[str, list[str]] = {}
    for name, pipeline in pipelines.items():
        rows = [
            _image_row(pipeline, example, asked, k, gallery_vectors, gallery_phash)
            for example in examples
            for asked in (question, None)
        ]
        signatures[name] = [row["decision"] for row in rows if row["asked"]]
        report["variants"][name] = _image_summary(rows, k, resampling)
    reference = next(iter(signatures))
    report["decision_agreement"] = {
        "reference": reference,
        "compared_with": {
            name: {
                "images": len(signature),
                "differences": sum(
                    1 for ours, theirs in zip(signatures[reference], signature, strict=True) if ours != theirs
                ),
            }
            for name, signature in signatures.items()
            if name != reference
        },
    }
    return report


def _image_row(
    pipeline: SlicePipeline,
    example: FusionExample,
    question: str | None,
    k: int,
    gallery_vectors: Mapping[str, Sequence[float]],
    gallery_phash: Mapping[str, str | None],
) -> dict[str, Any]:
    result = pipeline.answer_embedding(example.vector, question)
    answer, pack = result.answer, result.pack
    visual_ids = [item.image_id for item in pack.visual]
    identified = isinstance(result.decision, Identified)
    return {
        "image_id": example.image_id,
        "group_id": example.source_group_id,
        "label_status": example.label_status,
        "truth": example.landmark_id if example.is_known else None,
        "site_id": example.site_id,
        "asked": question is not None,
        "decision": _decision(result),
        "decision_site": result.decision.top.site_id if isinstance(result.decision, Identified) else None,
        "confidence": round(result.decision.confidence, 6)
        if isinstance(result.decision, Identified)
        else None,
        "hit_landmarks": [hit.landmark_id for hit in result.hits[:k]],
        "answer_abstained": answer.abstained,
        "said_something": bool(answer.sentences) or bool(answer.claims),
        "statements": len(quoted_statements(answer)),
        "pack_visual": len(pack.visual),
        "pack_text": len(pack.text),
        "site_hint": pack.site_hint is not None,
        "weak_match_caveat": LOW_CONFIDENCE_NOTICE in answer.notice_codes,
        "evidence_groups": len({item.source_group_id for item in pack.visual}),
        "duplicate_pairs": near_duplicate_pairs(visual_ids, gallery_vectors, gallery_phash)
        if identified
        else 0,
        "wrong_identity_images": sum(
            1 for item in pack.visual if example.is_known and item.landmark_id != example.landmark_id
        ),
        "withdrawn_by_citation_check": _withdrawn(result),
        "failed_closed": _failed_closed(result),
        **citation_counts(answer, pack),
    }


def _image_summary(rows: Sequence[Mapping[str, Any]], k: int, resampling: Resampling) -> dict[str, Any]:
    asked = [row for row in rows if row["asked"]]
    known = [row for row in asked if row["truth"] is not None]
    identified_known = [row for row in known if row["decision"] != "unknown"]
    unknown = [row for row in rows if row["decision"] == "unknown"]
    distractors = [row for row in asked if row["label_status"] in _DISTRACTORS]
    accepted = [row for row in distractors if row["decision"] != "unknown"]
    ambiguous = [row for row in asked if row["label_status"] == LabelStatus.AMBIGUOUS.value]
    ambiguous_accepted = [row for row in ambiguous if row["decision"] != "unknown"]
    low = [row for row in asked if row["confidence"] is not None and row["confidence"] < LOW_CONFIDENCE]
    return {
        "known": {
            "n": len(known),
            f"visual_recall@{k}": share(
                [(row["group_id"], row["truth"] in row["hit_landmarks"]) for row in known], resampling
            ),
            "visual_recall@1": share(
                [(row["group_id"], row["hit_landmarks"][:1] == [row["truth"]]) for row in known], resampling
            ),
            "identified_correct": sum(1 for row in known if row["decision"] == row["truth"]),
            "identified_wrong": sum(1 for row in identified_known if row["decision"] != row["truth"]),
            "unknown": len(known) - len(identified_known),
            "per_landmark": _per_landmark(known, k),
        },
        "evidence": {
            "packs": len(identified_known),
            "mean_images": _mean([row["pack_visual"] for row in identified_known]),
            "mean_distinct_photographers": _mean([row["evidence_groups"] for row in identified_known]),
            "single_photographer_packs": sum(
                1 for row in identified_known if row["evidence_groups"] == 1 and row["pack_visual"]
            ),
            "packs_without_images": sum(1 for row in identified_known if not row["pack_visual"]),
            "near_duplicate_pairs_inside_packs": sum(row["duplicate_pairs"] for row in identified_known),
            "packs_with_wrong_identity_images": sum(
                1 for row in identified_known if row["wrong_identity_images"]
            ),
        },
        "unknown_decisions": {
            "answers": len(unknown),
            "with_a_sentence_or_claim": sum(1 for row in unknown if row["said_something"]),
            "with_evidence_items": sum(1 for row in unknown if row["pack_visual"] or row["pack_text"]),
            "not_marked_abstained": sum(1 for row in unknown if not row["answer_abstained"]),
            "site_hints": sum(1 for row in unknown if row["site_hint"]),
        },
        "accepted_distractors": {
            "images": len(distractors),
            "accepted": len(accepted),
            "by_label_status": dict(sorted(Counter(row["label_status"] for row in accepted).items())),
            "with_statements_quoted": sum(1 for row in accepted if row["statements"]),
            "with_weak_match_caveat": sum(1 for row in accepted if row["weak_match_caveat"]),
            "statements_quoted_without_caveat": sum(
                1 for row in accepted if row["statements"] and not row["weak_match_caveat"]
            ),
        },
        "ambiguous": {
            "images": len(ambiguous),
            "accepted": len(ambiguous_accepted),
            "accepted_at_their_site": sum(
                1 for row in ambiguous_accepted if row["decision_site"] == row["site_id"]
            ),
            "accepted_at_another_site": sum(
                1 for row in ambiguous_accepted if row["decision_site"] != row["site_id"]
            ),
            "accepted_with_weak_match_caveat": sum(
                1 for row in ambiguous_accepted if row["weak_match_caveat"]
            ),
        },
        "answers_failed_closed": sum(1 for row in rows if row["failed_closed"]),
        "low_confidence": {
            "identifications": len(low),
            "without_caveat": sum(
                1 for row in low if not row["answer_abstained"] and not row["weak_match_caveat"]
            ),
        },
        "citations": _citation_totals(rows),
        "rows": [{key: row[key] for key in _ROW_KEYS} for row in asked],
    }


_ROW_KEYS: Final = (
    "image_id",
    "label_status",
    "truth",
    "decision",
    "confidence",
    "hit_landmarks",
    "statements",
    "weak_match_caveat",
    "evidence_groups",
    "duplicate_pairs",
)


def _per_landmark(known: Sequence[Mapping[str, Any]], k: int) -> dict[str, Any]:
    table: dict[str, dict[str, int]] = {}
    for row in known:
        entry = table.setdefault(row["truth"], {"n": 0, "hits": 0, "correct": 0, "wrong": 0, "unknown": 0})
        entry["n"] += 1
        entry["hits"] += int(row["truth"] in row["hit_landmarks"])
        key = (
            "unknown"
            if row["decision"] == "unknown"
            else "correct"
            if row["decision"] == row["truth"]
            else "wrong"
        )
        entry[key] += 1
    return {
        landmark: {**entry, f"visual_recall@{k}": round(entry["hits"] / entry["n"], _DIGITS)}
        for landmark, entry in sorted(table.items())
    }


def _mean(values: Sequence[float]) -> float | None:
    return round(mean(values), 3) if values else None


def _citation_totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    sentences = sum(row["sentences"] for row in rows)
    citations = sum(row["citations"] for row in rows)
    return {
        "answers": len(rows),
        "answers_with_sentences": sum(1 for row in rows if row["sentences"]),
        "citation_presence": ratio(sum(row["cited_sentences"] for row in rows), sentences),
        "citation_validity": ratio(sum(row["valid_citations"] for row in rows), citations),
        "answers_withdrawn_by_citation_check": sum(1 for row in rows if row["withdrawn_by_citation_check"]),
    }


def end_to_end_suite(
    pipelines: Mapping[str, SlicePipeline],
    examples: Sequence[FusionExample],
    cases: Sequence[AnswerCase],
    *,
    resampling: Resampling,
    max_examples: int,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Every known image asked every case of its true landmark, per variant."""
    known = sorted((example for example in examples if example.is_known), key=lambda item: item.image_id)
    by_landmark: dict[str, list[AnswerCase]] = {}
    for case in cases:
        by_landmark.setdefault(case.landmark_id, []).append(case)
    report: dict[str, Any] = {
        "images": len(known),
        "cases": len(cases),
        "pairs": sum(len(by_landmark.get(str(example.landmark_id), ())) for example in known),
        "case_order": {
            landmark: [case.case_id for case in members] for landmark, members in sorted(by_landmark.items())
        },
        "class_codes": dict(CLASS_CODES),
        "variants": {},
    }
    reference_name = next(iter(pipelines))
    reference_rows: list[dict[str, Any]] = []
    for name, pipeline in pipelines.items():
        rows: list[dict[str, Any]] = []
        for index, example in enumerate(known):
            for case in by_landmark.get(str(example.landmark_id), ()):
                rows.append(pair_row(pipeline, example, case))
            if progress is not None and (index + 1) % 10 == 0:
                progress(f"end to end {name}: {index + 1}/{len(known)} images")
        report["variants"][name] = _end_to_end_summary(rows, resampling, max_examples)
        if name == reference_name:
            reference_rows = rows
        else:
            report["variants"][name]["difference_from_reference"] = paired_differences(
                reference_rows, rows, reference_name, resampling
            )
    return report


def paired_differences(
    reference: Sequence[Row], other: Sequence[Row], reference_name: str, resampling: Resampling
) -> dict[str, Any]:
    """Variant minus reference on the same image-question pairs. The interval resamples photographer groups
    and questions together; ``pairs_changed`` counts the pairs on which the two differ."""
    ours = {(row["image_id"], row["case_id"]): row for row in reference}

    def difference(subset: Sequence[Row], flag: Callable[[Row], bool]) -> dict[str, Any]:
        cells: dict[str, dict[str, tuple[float, float]]] = {}
        total, changed = 0.0, 0
        for row in subset:
            delta = float(flag(row)) - float(flag(ours[(row["image_id"], row["case_id"])]))
            total += delta
            changed += int(delta != 0)
            top, bottom = cells.setdefault(row["group_id"], {}).get(row["case_id"], (0.0, 0.0))
            cells[row["group_id"]][row["case_id"]] = (top + delta, bottom + 1.0)
        interval = crossed_bootstrap_ratio(cells, resampling.seed, resampling.samples)
        return {
            "value": round(total / len(subset), _DIGITS) if subset else None,
            "ci95": [round(interval[0], _DIGITS), round(interval[1], _DIGITS)] if interval else None,
            "n": len(subset),
            "pairs_changed": changed,
        }

    answerable = [row for row in other if row["expected"] not in {EXPECT_ABSTAIN, EXPECT_NOTICE}]
    should_abstain = [row for row in other if row["expected"] == EXPECT_ABSTAIN]
    return {
        "reference": reference_name,
        "answerable_correct": difference(answerable, lambda row: row["correct"]),
        "answerable_answered": difference(answerable, lambda row: row["answered"]),
        "unsupported_answers": difference(should_abstain, lambda row: row["answered"]),
        "behaviour_as_expected": difference(other, lambda row: row["behaviour_ok"]),
    }


def pair_row(pipeline: SlicePipeline, example: FusionExample, case: AnswerCase) -> dict[str, Any]:
    """One image asked one question, scored against the case's gold."""
    result = pipeline.answer_embedding(example.vector, case.question)
    answer, pack = result.answer, result.pack
    statements = quoted_statements(answer)
    outcome = judge(
        case,
        quoted=[text for text, _cited in statements],
        notice_codes=answer.notice_codes,
        answer_text=answer.full_text,
        status=answer.status.value,
    )
    identified = pack.identified_landmark_id
    # One definition of "correct" everywhere: the class, which also rejects an answer that holds every
    # gold element together with a string the case forbids.
    classification = classify(case, outcome)
    passages = {item.chunk_id: item for item in passages_annotated(pipeline, result)}
    cited = [chunk_id for _text, chunk_ids in statements for chunk_id in chunk_ids]
    report = result.claim_verification
    drafted = [
        verdict
        for verdict in (report.verdicts if report is not None else ())
        if verdict.kind is ClaimKind.SOURCE_STATEMENT
    ]
    sent = [verdict for verdict in drafted if not verdict.rejected]
    return {
        "image_id": example.image_id,
        "group_id": example.source_group_id,
        "truth": example.landmark_id,
        "case_id": case.case_id,
        "category": case.category,
        "expected": case.expected,
        "decision": _decision(result),
        "recognised": identified == example.landmark_id,
        "classification": classification,
        "answered": outcome.answered,
        "correct": classification == CORRECT,
        "behaviour_ok": outcome.behaviour_ok,
        "elements_satisfied": outcome.elements_satisfied,
        "elements_total": outcome.elements_total,
        "forbidden_found": bool(outcome.forbidden_found),
        "notices_missing": list(outcome.notices_missing),
        "statements": len(statements),
        "text_evidence": len(pack.text),
        "wrong_landmark_citations": sum(
            1 for chunk_id in cited if chunk_id in passages and passages[chunk_id].landmark_id != identified
        ),
        "typed_claims": report is not None,
        "claims_drafted": len(drafted),
        "claims_sent": len(sent),
        "checks_failed": {
            dimension: sum(1 for verdict in drafted if getattr(verdict, dimension) is Check.FAILED)
            for dimension in DIMENSIONS
            if dimension != FACTUAL_SUPPORT
        },
        "factual_support": dict(Counter(verdict.factual_support.value for verdict in sent)),
        "withdrawn_by_citation_check": _withdrawn(result),
        "failed_closed": _failed_closed(result),
        "excerpt": " | ".join(text for text, _ids in statements)[:_EXCERPT],
        **citation_counts(answer, pack),
    }


def _end_to_end_summary(
    rows: Sequence[Mapping[str, Any]], resampling: Resampling, max_examples: int
) -> dict[str, Any]:
    answerable = [row for row in rows if row["expected"] not in {EXPECT_ABSTAIN, EXPECT_NOTICE}]
    should_abstain = [row for row in rows if row["expected"] == EXPECT_ABSTAIN]
    recognised = [row for row in rows if row["recognised"]]
    unknown = [row for row in rows if row["decision"] == "unknown"]
    misidentified = [row for row in rows if row["decision"] != "unknown" and not row["recognised"]]
    no_text = [row for row in rows if row["decision"] != "unknown" and not row["text_evidence"]]

    def crossed(subset: Sequence[Row], flag: Callable[[Row], bool]) -> dict[str, Any]:
        cells: dict[str, dict[str, tuple[float, float]]] = {}
        for row in subset:
            top, bottom = cells.setdefault(row["group_id"], {}).get(row["case_id"], (0.0, 0.0))
            cells[row["group_id"]][row["case_id"]] = (top + float(flag(row)), bottom + 1.0)
        interval = crossed_bootstrap_ratio(cells, resampling.seed, resampling.samples)
        return ratio(sum(1 for row in subset if flag(row)), len(subset), interval)

    return {
        "pairs": len(rows),
        "images": len({row["image_id"] for row in rows}),
        "photographer_groups": len({row["group_id"] for row in rows}),
        "recognition": {
            "pairs_recognised": len(recognised),
            "pairs_unknown": len(unknown),
            "pairs_misidentified": len(misidentified),
        },
        "classification": dict(Counter(row["classification"] for row in rows)),
        "answerable": _answerable_block(answerable, crossed),
        "answerable_given_recognised": _answerable_block(
            [row for row in answerable if row["recognised"]], crossed
        ),
        "should_not_be_answered": {
            "pairs": len(should_abstain),
            "unsupported_answers": crossed(should_abstain, lambda row: row["answered"]),
            "appropriate_abstention": crossed(should_abstain, lambda row: not row["answered"]),
        },
        "behaviour_as_expected": crossed(rows, lambda row: row["behaviour_ok"]),
        "unknown_decision": {
            "pairs": len(unknown),
            "with_statements": sum(1 for row in unknown if row["statements"] or row["sentences"]),
        },
        "empty_text_evidence": {
            "pairs": len(no_text),
            "with_statements": sum(1 for row in no_text if row["statements"]),
        },
        "misidentified": {
            "pairs": len(misidentified),
            "with_statements": sum(1 for row in misidentified if row["statements"]),
        },
        "wrong_landmark_citations": sum(row["wrong_landmark_citations"] for row in rows),
        "answers_failed_closed": sum(1 for row in rows if row["failed_closed"]),
        "claims": _claim_totals(rows),
        "citations": _citation_totals(rows),
        "by_category": _by_category(answerable),
        "by_landmark": _by_landmark(answerable),
        "matrix": _matrix(rows),
        "examples": _examples(rows, max_examples),
    }


def _answerable_block(
    answerable: Sequence[Mapping[str, Any]],
    crossed: Callable[[Sequence[Mapping[str, Any]], Callable[[Mapping[str, Any]], bool]], dict[str, Any]],
) -> dict[str, Any]:
    answered = [row for row in answerable if row["answered"]]
    return {
        "pairs": len(answerable),
        "coverage": crossed(answerable, lambda row: row["answered"]),
        "correct": crossed(answerable, lambda row: row["correct"]),
        "correct_of_answered": crossed(answered, lambda row: row["correct"]),
        "partially_correct": crossed(answerable, lambda row: row["classification"] == "partially_correct"),
        "incorrect": crossed(answerable, lambda row: row["classification"] == "incorrect"),
        "no_answer": crossed(answerable, lambda row: not row["answered"]),
        "no_answer_because_image_rejected": sum(
            1 for row in answerable if not row["answered"] and row["decision"] == "unknown"
        ),
        "no_answer_after_correct_recognition": sum(
            1 for row in answerable if not row["answered"] and row["recognised"]
        ),
        "gold_elements": ratio(
            sum(row["elements_satisfied"] for row in answerable),
            sum(row["elements_total"] for row in answerable),
        ),
    }


def _claim_totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Rule checks of the claim verifier over every source statement the generator drafted. ``None`` for a
    policy without typed claims (the template). No person judged any claim."""
    if not any(row["typed_claims"] for row in rows):
        return None
    drafted = sum(row["claims_drafted"] for row in rows)
    failed: Counter[str] = Counter()
    support: Counter[str] = Counter()
    for row in rows:
        failed.update(row["checks_failed"])
        support.update(row["factual_support"])
    return {
        "method": "rule checks by the claim verifier; no human judged any claim",
        "source_statements_drafted": drafted,
        "source_statements_sent": ratio(sum(row["claims_sent"] for row in rows), drafted),
        "source_statements_withheld_by_verification": drafted - sum(row["claims_sent"] for row in rows),
        "drafted_statements_failing_a_check": dict(sorted(failed.items())),
        "factual_support_of_sent_statements": dict(sorted(support.items())),
    }


def _by_category(answerable: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    table: dict[str, list[Mapping[str, Any]]] = {}
    for row in answerable:
        table.setdefault(row["category"], []).append(row)
    return {
        category: {
            "pairs": len(members),
            "answered": sum(1 for row in members if row["answered"]),
            "correct": sum(1 for row in members if row["correct"]),
        }
        for category, members in sorted(table.items())
    }


def _by_landmark(answerable: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    table: dict[str, list[Mapping[str, Any]]] = {}
    for row in answerable:
        table.setdefault(str(row["truth"]), []).append(row)
    return {
        landmark: {
            "pairs": len(members),
            "recognised": sum(1 for row in members if row["recognised"]),
            "answered": sum(1 for row in members if row["answered"]),
            "correct": sum(1 for row in members if row["correct"]),
        }
        for landmark, members in sorted(table.items())
    }


def _matrix(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Per image: its group, its true landmark, the decision and one class letter per case in case order.
    Enough to recompute every classification-based number and its interval from the artifact."""
    table: dict[str, dict[str, Any]] = {}
    for row in rows:
        entry = table.setdefault(
            row["image_id"],
            {"group_id": row["group_id"], "truth": row["truth"], "decision": row["decision"], "codes": ""},
        )
        entry["codes"] += CLASS_CODES[row["classification"]]
    return table


def _examples(rows: Sequence[Mapping[str, Any]], limit: int) -> dict[str, list[dict[str, Any]]]:
    """A few rows per failing class, the same ones on every run (first by image and case id)."""
    examples: dict[str, list[dict[str, Any]]] = {}
    ordered = sorted(rows, key=lambda row: (row["case_id"], row["image_id"]))
    for row in ordered:
        name = row["classification"]
        if name in {"correct", "correct_abstention", "not_scored"}:
            continue
        bucket = examples.setdefault(name, [])
        if len(bucket) < limit and all(item["case_id"] != row["case_id"] for item in bucket):
            bucket.append(
                {
                    key: row[key]
                    for key in ("image_id", "case_id", "category", "decision", "recognised", "excerpt")
                }
            )
    return examples
