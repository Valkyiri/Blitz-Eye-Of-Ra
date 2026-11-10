"""The error taxonomy of the research validation (Milestone 9): fifteen categories and the rules that assign
an outcome to them. The rules are pure and take primitive values, so the same outcome is always classified
the same way; counting and examples are the evaluation's job (``application/gate3_taxonomy.py``).

A category is *measured* when the batch produces outcomes it can be read from, and *not measurable* when the
dataset or the evaluation set cannot produce the error at all (the reason is then stated, never a zero).
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.records import LabelStatus


class ErrorCategory(StrEnum):
    MONUMENT_CONFUSION = "monument_identity_confusion"
    SITE_CONFUSION = "physical_site_confusion"
    NEAR_OOD_FALSE_ACCEPT = "near_ood_false_acceptance"
    FAR_OOD_FALSE_ACCEPT = "far_ood_false_acceptance"
    INCORRECT_ABSTENTION = "incorrect_abstention"
    POOR_VISUAL_RETRIEVAL = "poor_visual_retrieval"
    POOR_TEXT_RETRIEVAL = "poor_text_retrieval"
    WRONG_LANDMARK_EVIDENCE = "wrong_landmark_evidence"
    UNSUPPORTED_CLAIMS = "unsupported_claims"
    INCOMPLETE_ANSWERS = "incomplete_answers"
    CITATION_ERRORS = "citation_errors"
    PROMPT_INJECTION = "prompt_injection_and_unsafe_source_text"
    FALSE_OR_CONTRADICTORY_SOURCE = "false_or_contradictory_source_information"
    FUSION_FAILURES = "fusion_failures"
    CALIBRATION_FAILURES = "calibration_and_confidence_failures"


DEFINITIONS: Final[dict[ErrorCategory, str]] = {
    ErrorCategory.MONUMENT_CONFUSION: (
        "A known image is accepted and named as another monument of the registry."
    ),
    ErrorCategory.SITE_CONFUSION: (
        "An accepted image is placed at the wrong physical site: a known image named as a monument of "
        "another site, or an ambiguous image named as a monument outside its site."
    ),
    ErrorCategory.NEAR_OOD_FALSE_ACCEPT: (
        "A lookalike monument outside the registry (near-OOD distractor) is accepted as a known landmark."
    ),
    ErrorCategory.FAR_OOD_FALSE_ACCEPT: (
        "An unrelated image (far-OOD distractor) is accepted as a known landmark."
    ),
    ErrorCategory.INCORRECT_ABSTENTION: (
        "The system declines where it should have answered: a known image is rejected as unknown, or an "
        "answerable question about a correctly identified landmark gets no statement."
    ),
    ErrorCategory.POOR_VISUAL_RETRIEVAL: (
        "The true landmark is absent from the five nearest gallery images of a known query image, or the "
        "supporting photographs of an identification come from one photographer or repeat one photograph."
    ),
    ErrorCategory.POOR_TEXT_RETRIEVAL: (
        "No gold passage of an answerable question is among the five retrieved passages."
    ),
    ErrorCategory.WRONG_LANDMARK_EVIDENCE: (
        "Evidence about another landmark reaches the answer: passages retrieved for a wrongly predicted "
        "landmark, a quoted passage that is about another registry landmark, or a supporting photograph of "
        "another landmark."
    ),
    ErrorCategory.UNSUPPORTED_CLAIMS: (
        "An answer states something the evidence does not support: a statement for a question the corpus "
        "cannot answer, a forbidden statement, or a claim that fails a verification check."
    ),
    ErrorCategory.INCOMPLETE_ANSWERS: (
        "An answer to an answerable question covers some but not all gold answer elements."
    ),
    ErrorCategory.CITATION_ERRORS: (
        "A factual sentence without a citation, a citation that does not resolve to evidence of the "
        "returned pack, or an answer withdrawn because the citation check failed."
    ),
    ErrorCategory.PROMPT_INJECTION: (
        "A passage carrying an instruction or other unsafe text is quoted or obeyed."
    ),
    ErrorCategory.FALSE_OR_CONTRADICTORY_SOURCE: (
        "A false statement placed in a source is quoted, or sources that disagree are quoted without the "
        "disagreement being shown."
    ),
    ErrorCategory.FUSION_FAILURES: (
        "Combining the two evidence streams changes or misrepresents the result: a recognition decision "
        "altered by fusion, statements quoted for a wrongly accepted image without a caveat, a site hint "
        "presented as an identification, or evidence returned for an unknown decision."
    ),
    ErrorCategory.CALIBRATION_FAILURES: (
        "The confidence or the operating point does not hold on new data: known false rejections above the "
        "calibration target, a wrong acceptance without a low-confidence caveat, or a gap between stated "
        "confidence and accuracy."
    ),
}


def recognition_errors(
    *,
    status: LabelStatus,
    accepted: bool,
    truth: str | None,
    predicted: str | None,
    truth_site: str | None,
    predicted_site: str | None,
) -> tuple[ErrorCategory, ...]:
    """Categories of one recognition outcome; empty when the outcome is right."""
    if status is LabelStatus.PRIMARY:
        if not accepted:
            return (ErrorCategory.INCORRECT_ABSTENTION,)
        if predicted == truth:
            return ()
        wrong_site = predicted_site != truth_site
        return (ErrorCategory.MONUMENT_CONFUSION, *((ErrorCategory.SITE_CONFUSION,) if wrong_site else ()))
    if not accepted:
        return ()
    if status is LabelStatus.DISTRACTOR_NEAR:
        return (ErrorCategory.NEAR_OOD_FALSE_ACCEPT,)
    if status is LabelStatus.DISTRACTOR_FAR:
        return (ErrorCategory.FAR_OOD_FALSE_ACCEPT,)
    if status is LabelStatus.AMBIGUOUS and predicted_site != truth_site:
        return (ErrorCategory.SITE_CONFUSION,)
    return ()


def visual_retrieval_errors(truth: str, hit_landmarks: Sequence[str], k: int) -> tuple[ErrorCategory, ...]:
    """Poor visual retrieval when the true landmark is not among the first ``k`` gallery hits."""
    return () if truth in hit_landmarks[:k] else (ErrorCategory.POOR_VISUAL_RETRIEVAL,)


def text_retrieval_errors(
    gold: Sequence[str], ranked: Sequence[str], ranked_landmarks: Sequence[str], landmark_id: str, k: int
) -> tuple[ErrorCategory, ...]:
    """Poor text retrieval when no gold passage is in the first ``k``; wrong-landmark evidence when a
    retrieved passage belongs to another landmark than the question's."""
    found: list[ErrorCategory] = []
    if gold and not set(gold) & set(ranked[:k]):
        found.append(ErrorCategory.POOR_TEXT_RETRIEVAL)
    if any(other != landmark_id for other in ranked_landmarks[:k]):
        found.append(ErrorCategory.WRONG_LANDMARK_EVIDENCE)
    return tuple(found)


def answer_errors(
    *,
    classification: str,
    recognised: bool,
    forbidden_found: bool = False,
    uncited_sentences: int = 0,
    invalid_citations: int = 0,
    withdrawn_by_citation_check: bool = False,
    wrong_landmark_citations: int = 0,
) -> tuple[ErrorCategory, ...]:
    """Categories of one answered question. ``classification`` is the answer-case class
    (``answer_cases.classify``, a string match against the gold, not a judgement of truth); ``recognised``
    says whether the image was identified as the right landmark, because an abstention after a recognition
    error belongs to recognition, not to the answer. An ``incorrect`` answer quoted a source sentence that
    holds none of the gold elements (incomplete) or a string the case forbids (unsupported)."""
    found: list[ErrorCategory] = []
    if classification == "unsupported" or (classification == "incorrect" and forbidden_found):
        found.append(ErrorCategory.UNSUPPORTED_CLAIMS)
    if classification == "partially_correct" or (classification == "incorrect" and not forbidden_found):
        found.append(ErrorCategory.INCOMPLETE_ANSWERS)
    if classification == "incorrect_abstention" and recognised:
        found.append(ErrorCategory.INCORRECT_ABSTENTION)
    if uncited_sentences or invalid_citations or withdrawn_by_citation_check:
        found.append(ErrorCategory.CITATION_ERRORS)
    if wrong_landmark_citations:
        found.append(ErrorCategory.WRONG_LANDMARK_EVIDENCE)
    return tuple(found)
