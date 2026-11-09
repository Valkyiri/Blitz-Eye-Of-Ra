"""Invariants of recognition decisions and image evidence."""

from __future__ import annotations

import pytest

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.evidence import ImageEvidence
from eye_of_ra.domain.recognition import DecisionLevel, Hypothesis, Identified, Unknown, UnknownReason
from eye_of_ra.domain.records import ViewType


def _hypothesis(score: float, confidence: float = 0.5) -> Hypothesis:
    return Hypothesis("lm_edfu_temple", "site_edfu", score, confidence)


def test_identified_keeps_descending_hypotheses_and_exposes_top() -> None:
    decision = Identified((_hypothesis(0.9, 0.8), _hypothesis(0.4, 0.1)), confidence=0.8)
    assert decision.top.score == 0.9
    assert decision.level is DecisionLevel.MONUMENT


@pytest.mark.parametrize("confidence", [-0.1, 1.5])
def test_confidence_must_lie_in_the_unit_interval(confidence: float) -> None:
    with pytest.raises(DomainError):
        _hypothesis(0.5, confidence)
    with pytest.raises(DomainError):
        Identified((_hypothesis(0.5),), confidence=confidence)


def test_identified_requires_hypotheses_in_descending_score_order() -> None:
    with pytest.raises(DomainError, match="descending"):
        Identified((_hypothesis(0.2), _hypothesis(0.9)), confidence=0.5)


def test_identified_requires_at_least_one_hypothesis() -> None:
    with pytest.raises(DomainError, match="at least one"):
        Identified((), confidence=0.5)


def test_unknown_carries_reason_and_optional_hypotheses() -> None:
    decision = Unknown(UnknownReason.LOW_MARGIN)
    assert decision.hypotheses == ()
    assert decision.reason is UnknownReason.LOW_MARGIN


def test_evidence_requires_attribution_unless_public_domain() -> None:
    ImageEvidence("img_x", "lm_edfu_temple", 0.8, ViewType.FACADE, "https://example.invalid/a", "PDM-1.0")
    with pytest.raises(DomainError, match="attribution"):
        ImageEvidence(
            "img_x", "lm_edfu_temple", 0.8, ViewType.FACADE, "https://example.invalid/a", "CC-BY-4.0"
        )
    ImageEvidence(
        "img_x",
        "lm_edfu_temple",
        0.8,
        ViewType.FACADE,
        "https://example.invalid/a",
        "CC-BY-4.0",
        "Author, CC BY 4.0",
    )


@pytest.mark.parametrize("similarity", [-1.01, 1.01])
def test_evidence_similarity_is_bounded(similarity: float) -> None:
    with pytest.raises(DomainError, match="similarity"):
        ImageEvidence(
            "img_x", "lm_edfu_temple", similarity, ViewType.FACADE, "https://example.invalid/a", "CC0-1.0"
        )
