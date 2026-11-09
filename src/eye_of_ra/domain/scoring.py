"""Identity scores to an accept-or-abstain decision (D-006 generalised for the Milestone 5 comparison).

A ``Recognizer`` turns a query embedding into one score per identity (higher = more likely). A
``ScoreRule`` reduces those scores to a single unknown-detection score; a ``RecognitionPolicy`` thresholds
that score and produces the same ``Identified`` / ``Unknown`` decisions the pipeline already consumes. The
Milestone 4 baseline is the ``similarity_and_margin`` rule over nearest-neighbour scores.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.recognition import Hypothesis, Identified, RecognitionDecision, Unknown, UnknownReason


class ScoreRule(StrEnum):
    MAX_SCORE = "max_score"
    """Top identity score alone (nearest-gallery similarity for the baseline recognizer)."""
    MARGIN = "margin"
    """Top-1 minus top-2 identity score."""
    COMBINED = "combined"
    """Top score plus the margin (2*top - second): rewards absolute and relative evidence together."""
    SIMILARITY_AND_MARGIN = "similarity_and_margin"
    """Milestone 4 baseline: two thresholds, both must pass; the unknown score is the top score and the
    margin is checked separately."""


def ranked_scores(identity_scores: Mapping[str, float]) -> list[tuple[str, float]]:
    return sorted(identity_scores.items(), key=lambda item: (-item[1], item[0]))


def unknown_score(identity_scores: Mapping[str, float], rule: ScoreRule, score_floor: float) -> float:
    """The scalar an abstention threshold is applied to. ``score_floor`` stands in for a missing runner-up
    (-1 for cosine similarities, 0 for probabilities)."""
    ranked = ranked_scores(identity_scores)
    if not ranked:
        return score_floor
    top = ranked[0][1]
    second = ranked[1][1] if len(ranked) > 1 else score_floor
    if rule is ScoreRule.MARGIN:
        return top - second
    if rule is ScoreRule.COMBINED:
        return top + (top - second)
    return top


@dataclass(frozen=True, slots=True)
class RecognitionPolicy:
    """Threshold on ``unknown_score``; for ``SIMILARITY_AND_MARGIN`` a second threshold on the margin.

    ``confidence`` is a monotone rescaling of the rule score between the threshold and ``score_ceiling``
    (1.0 for cosine and probabilities, 2.0 for the combined rule), not a calibrated probability.
    """

    rule: ScoreRule
    threshold: float
    min_margin: float = 0.0
    score_floor: float = -1.0

    def __post_init__(self) -> None:
        if self.min_margin < 0.0:
            raise DomainError("min_margin must be non-negative")
        if self.rule is not ScoreRule.SIMILARITY_AND_MARGIN and self.min_margin:
            raise DomainError("only the similarity_and_margin rule uses min_margin")

    @property
    def score_ceiling(self) -> float:
        return 2.0 if self.rule is ScoreRule.COMBINED else 1.0

    def confidence_for(self, rule_score: float) -> float:
        span = self.score_ceiling - self.threshold
        if span <= 0:
            return 1.0 if rule_score >= self.threshold else 0.0
        return min(1.0, max(0.0, (rule_score - self.threshold) / span))

    def accepts(self, identity_scores: Mapping[str, float]) -> bool:
        return isinstance(self.decide(identity_scores, {}), Identified)

    def decide(self, identity_scores: Mapping[str, float], sites: Mapping[str, str]) -> RecognitionDecision:
        ranked = ranked_scores(identity_scores)
        if not ranked:
            return Unknown(UnknownReason.NO_GALLERY)
        score = unknown_score(identity_scores, self.rule, self.score_floor)
        confidence = self.confidence_for(score)
        hypotheses = tuple(
            Hypothesis(landmark_id, sites.get(landmark_id, ""), value, confidence if i == 0 else 0.0)
            for i, (landmark_id, value) in enumerate(ranked)
        )
        if score < self.threshold:
            reason = (
                UnknownReason.LOW_MARGIN if self.rule is ScoreRule.MARGIN else UnknownReason.LOW_SIMILARITY
            )
            return Unknown(reason, hypotheses)
        if self.rule is ScoreRule.SIMILARITY_AND_MARGIN:
            second = ranked[1][1] if len(ranked) > 1 else self.score_floor
            if ranked[0][1] - second < self.min_margin:
                return Unknown(UnknownReason.LOW_MARGIN, hypotheses)
        return Identified(hypotheses, confidence=confidence)
