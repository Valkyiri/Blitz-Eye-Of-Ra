"""Visual evidence (FR-3): a gallery image offered in support of a hypothesis, with provenance and license."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.licensing import PUBLIC_DOMAIN_LICENSES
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
