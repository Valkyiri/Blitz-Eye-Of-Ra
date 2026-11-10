"""Evidence (FR-3, FR-5, D-004): visual and text evidence with provenance, fused into a typed pack."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.licensing import PUBLIC_DOMAIN_LICENSES
from eye_of_ra.domain.recognition import Hypothesis, Identified, RecognitionDecision, UnknownReason
from eye_of_ra.domain.records import ViewType

_MIN_SIMILARITY: Final = -1.0
_MAX_SIMILARITY: Final = 1.0


@dataclass(frozen=True, slots=True)
class ImageEvidence:
    image_id: str
    landmark_id: str
    similarity: float
    view_type: ViewType
    source_url: str
    license: str
    attribution_text: str | None = None
    source_group_id: str = ""
    """Photographer group of the reference image (dataset protocol unit of assignment)."""
    rank: int | None = None
    """Position of the image among the gallery hits of its landmark (1 = closest), before selection."""

    def __post_init__(self) -> None:
        if not _MIN_SIMILARITY <= self.similarity <= _MAX_SIMILARITY:
            raise DomainError(f"similarity must be within [-1, 1], got {self.similarity}")
        if self.license not in PUBLIC_DOMAIN_LICENSES and not self.attribution_text:
            raise DomainError(f"evidence {self.image_id} under {self.license} requires attribution text")
        if self.rank is not None and self.rank < 1:
            raise DomainError(f"rank of {self.image_id} must be positive")


@dataclass(frozen=True, slots=True)
class TextEvidence:
    """One corpus chunk with provenance. ``position`` is the chunk's order inside its document, ``section``
    its heading path and ``scope`` how its source relates to the landmark (landmark, site or mention)."""

    chunk_id: str
    doc_id: str
    landmark_id: str
    text: str
    source_url: str
    license: str
    attribution_text: str
    lang: str
    score: float
    position: int
    section: str = ""
    scope: str = "landmark"
    support: float | None = None
    """Share of the question's content tokens the passage contains (``None`` for overview passages)."""
    related_landmark_ids: tuple[str, ...] = ()
    """Other registry landmarks the passage names; such a passage is not quoted unless asked about them."""

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise DomainError(f"text evidence {self.chunk_id} is empty")
        if not self.attribution_text:
            raise DomainError(f"text evidence {self.chunk_id} requires attribution text")
        if self.support is not None and not 0.0 <= self.support <= 1.0:
            raise DomainError(f"support of {self.chunk_id} must lie in [0, 1], got {self.support}")


@dataclass(frozen=True, slots=True)
class SiteHint:
    """Where an abstained image most likely is, without naming a monument: the physical site shared by the
    hypotheses the recognizer could not separate, and those hypotheses (D-015 ambiguous case)."""

    site_id: str
    candidates: tuple[Hypothesis, ...]
    reason: UnknownReason

    def __post_init__(self) -> None:
        if not self.site_id or len(self.candidates) < 2:  # noqa: PLR2004 - a hint needs competing monuments
            raise DomainError("a site hint needs a site and at least two competing hypotheses")
        if any(candidate.site_id != self.site_id for candidate in self.candidates):
            raise DomainError("every site-hint candidate must belong to the hinted site")


@dataclass(frozen=True, slots=True)
class EvidencePack:
    """Typed fusion output (D-004): the recognition decision and both evidence streams, never free text.
    ``site_hint`` is set only for an abstention between monuments of one site; an abstained pack carries no
    evidence items."""

    decision: RecognitionDecision
    visual: tuple[ImageEvidence, ...]
    text: tuple[TextEvidence, ...]
    coverage_flags: frozenset[str] = frozenset()
    site_hint: SiteHint | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.decision, Identified) and (self.visual or self.text):
            raise DomainError("an abstained decision cannot carry evidence items")
        if self.site_hint is not None and isinstance(self.decision, Identified):
            raise DomainError("a site hint only accompanies an abstention")

    @property
    def identified_landmark_id(self) -> str | None:
        return self.decision.top.landmark_id if isinstance(self.decision, Identified) else None

    @property
    def evidence_ids(self) -> frozenset[str]:
        return frozenset(item.image_id for item in self.visual) | frozenset(
            item.chunk_id for item in self.text
        )
