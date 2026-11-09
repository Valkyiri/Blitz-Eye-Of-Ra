"""Baseline abstention policy (D-006): per-identity 1-NN aggregation, similarity and margin thresholds."""

from __future__ import annotations

import pytest

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.recognition import AbstentionPolicy, GalleryHit, Identified, Unknown, UnknownReason

SITES = {"lm_a": "site_a", "lm_b": "site_b"}
POLICY = AbstentionPolicy(min_similarity=0.5, min_margin=0.1)


def test_rank_keeps_best_similarity_per_identity_in_descending_order() -> None:
    hits = [GalleryHit("i1", "lm_a", 0.6), GalleryHit("i2", "lm_b", 0.9), GalleryHit("i3", "lm_a", 0.8)]
    ranked = POLICY.rank(hits, SITES)
    assert [(h.landmark_id, h.score, h.site_id) for h in ranked] == [
        ("lm_b", 0.9, "site_b"),
        ("lm_a", 0.8, "site_a"),
    ]


def test_no_hits_abstains_with_no_gallery() -> None:
    decision = POLICY.decide([], SITES)
    assert isinstance(decision, Unknown) and decision.reason is UnknownReason.NO_GALLERY


def test_low_similarity_abstains_and_keeps_hypotheses() -> None:
    decision = POLICY.decide([GalleryHit("i1", "lm_a", 0.4)], SITES)
    assert isinstance(decision, Unknown)
    assert decision.reason is UnknownReason.LOW_SIMILARITY
    assert decision.hypotheses[0].landmark_id == "lm_a"


def test_low_margin_abstains() -> None:
    decision = POLICY.decide([GalleryHit("i1", "lm_a", 0.8), GalleryHit("i2", "lm_b", 0.75)], SITES)
    assert isinstance(decision, Unknown) and decision.reason is UnknownReason.LOW_MARGIN


def test_clear_winner_is_identified_with_rescaled_confidence() -> None:
    decision = POLICY.decide([GalleryHit("i1", "lm_a", 0.75), GalleryHit("i2", "lm_b", 0.3)], SITES)
    assert isinstance(decision, Identified)
    assert decision.top.landmark_id == "lm_a"
    assert decision.confidence == pytest.approx(0.5)  # (0.75 - 0.5) / (1 - 0.5)


def test_single_identity_counts_as_full_margin() -> None:
    decision = POLICY.decide([GalleryHit("i1", "lm_a", 0.9)], SITES)
    assert isinstance(decision, Identified)


@pytest.mark.parametrize(("similarity", "margin"), [(1.5, 0.1), (-1.5, 0.1), (0.5, -0.1)])
def test_invalid_thresholds_are_rejected(similarity: float, margin: float) -> None:
    with pytest.raises(DomainError):
        AbstentionPolicy(min_similarity=similarity, min_margin=margin)
