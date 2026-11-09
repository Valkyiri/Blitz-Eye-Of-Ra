"""Evidence (FR-3, FR-5, D-004): visual and text evidence with provenance, fused into a typed pack."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.licensing import PUBLIC_DOMAIN_LICENSES
from eye_of_ra.domain.recognition import Identified, RecognitionDecision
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

    def __post_init__(self) -> None:
        if not _MIN_SIMILARITY <= self.similarity <= _MAX_SIMILARITY:
            raise DomainError(f"similarity must be within [-1, 1], got {self.similarity}")
        if self.license not in PUBLIC_DOMAIN_LICENSES and not self.attribution_text:
            raise DomainError(f"evidence {self.image_id} under {self.license} requires attribution text")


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

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise DomainError(f"text evidence {self.chunk_id} is empty")
        if not self.attribution_text:
            raise DomainError(f"text evidence {self.chunk_id} requires attribution text")
        if self.support is not None and not 0.0 <= self.support <= 1.0:
            raise DomainError(f"support of {self.chunk_id} must lie in [0, 1], got {self.support}")


@dataclass(frozen=True, slots=True)
class EvidencePack:
    """Typed fusion output (D-004): the recognition decision and both evidence streams, never free text."""

    decision: RecognitionDecision
    visual: tuple[ImageEvidence, ...]
    text: tuple[TextEvidence, ...]
    coverage_flags: frozenset[str] = frozenset()

    @property
    def identified_landmark_id(self) -> str | None:
        return self.decision.top.landmark_id if isinstance(self.decision, Identified) else None

    @property
    def evidence_ids(self) -> frozenset[str]:
        return frozenset(item.image_id for item in self.visual) | frozenset(
            item.chunk_id for item in self.text
        )
