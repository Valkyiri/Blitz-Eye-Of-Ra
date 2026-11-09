"""Recognition decisions (FR-2, D-005, D-006): ranked hypotheses, identification or explicit abstention, and
the baseline abstention policy (nearest-neighbour similarity plus top-1/top-2 margin, thresholds fitted on the
calib split)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.errors import DomainError

_UNIT_MIN: Final = 0.0
_UNIT_MAX: Final = 1.0


class DecisionLevel(StrEnum):
    MONUMENT = "monument"
    SITE = "site"


class UnknownReason(StrEnum):
    LOW_SIMILARITY = "low_similarity"
    LOW_MARGIN = "low_margin"
    NO_GALLERY = "no_gallery"
    INPUT_REJECTED = "input_rejected"


def _require_unit_interval(name: str, value: float) -> None:
    if not _UNIT_MIN <= value <= _UNIT_MAX:
        raise DomainError(f"{name} must be within [0, 1], got {value}")


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """One candidate identity with its physical site, a raw score and a confidence in [0, 1]."""

    landmark_id: str
    site_id: str
    score: float
    confidence: float

    def __post_init__(self) -> None:
        _require_unit_interval("confidence", self.confidence)


@dataclass(frozen=True, slots=True)
class Identified:
    hypotheses: tuple[Hypothesis, ...]
    confidence: float
    level: DecisionLevel = DecisionLevel.MONUMENT

    def __post_init__(self) -> None:
        if not self.hypotheses:
            raise DomainError("an identified decision needs at least one hypothesis")
        scores = [hypothesis.score for hypothesis in self.hypotheses]
        if scores != sorted(scores, reverse=True):
            raise DomainError("hypotheses must be ordered by descending score")
        _require_unit_interval("confidence", self.confidence)

    @property
    def top(self) -> Hypothesis:
        return self.hypotheses[0]


@dataclass(frozen=True, slots=True)
class Unknown:
    """Abstention with a reason code; hypotheses may be kept for diagnostics."""

    reason: UnknownReason
    hypotheses: tuple[Hypothesis, ...] = ()


RecognitionDecision = Identified | Unknown


@dataclass(frozen=True, slots=True)
class GalleryHit:
    """One gallery image returned by the index with its cosine similarity to the query."""

    image_id: str
    landmark_id: str
    similarity: float


@dataclass(frozen=True, slots=True)
class AbstentionPolicy:
    """Baseline policy (D-006): identity score = best similarity among its gallery images (1-NN per
    identity); abstain when the top score is below ``min_similarity`` or the top-1/top-2 identity margin is
    below ``min_margin``. Thresholds come from the calib split; ``confidence`` is a monotone rescaling of the
    top score, not a calibrated probability (recorded as a baseline limitation)."""

    min_similarity: float
    min_margin: float

    def __post_init__(self) -> None:
        if not -1.0 <= self.min_similarity <= 1.0 or self.min_margin < 0.0:
            raise DomainError("min_similarity must be within [-1, 1] and min_margin non-negative")

    def rank(self, hits: Sequence[GalleryHit], sites: Mapping[str, str]) -> tuple[Hypothesis, ...]:
        best: dict[str, float] = {}
        for hit in hits:
            if hit.similarity > best.get(hit.landmark_id, float("-inf")):
                best[hit.landmark_id] = hit.similarity
        ranked = sorted(best.items(), key=lambda item: (-item[1], item[0]))
        return tuple(
            Hypothesis(landmark_id, sites[landmark_id], score, self.confidence_for(score))
            for landmark_id, score in ranked
        )

    def confidence_for(self, score: float) -> float:
        span = _UNIT_MAX - self.min_similarity
        if span <= 0:
            return _UNIT_MAX if score >= self.min_similarity else _UNIT_MIN
        return min(_UNIT_MAX, max(_UNIT_MIN, (score - self.min_similarity) / span))

    def decide(self, hits: Sequence[GalleryHit], sites: Mapping[str, str]) -> RecognitionDecision:
        if not hits:
            return Unknown(UnknownReason.NO_GALLERY)
        hypotheses = self.rank(hits, sites)
        top = hypotheses[0]
        if top.score < self.min_similarity:
            return Unknown(UnknownReason.LOW_SIMILARITY, hypotheses)
        runner_up = hypotheses[1].score if len(hypotheses) > 1 else -1.0
        if top.score - runner_up < self.min_margin:
            return Unknown(UnknownReason.LOW_MARGIN, hypotheses)
        return Identified(hypotheses, confidence=top.confidence)
