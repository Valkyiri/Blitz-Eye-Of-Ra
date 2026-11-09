"""Recognition decisions (FR-2, D-005, D-006): ranked hypotheses, identification or explicit abstention."""

from __future__ import annotations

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
    """One candidate identity with its physical site, a raw score and an empirically calibrated confidence."""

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
