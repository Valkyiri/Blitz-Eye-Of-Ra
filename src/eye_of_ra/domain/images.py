"""Image values passed between adapters and use cases. Pixels only; metadata (EXIF, GPS) never travels."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from eye_of_ra.domain.errors import DomainError

RGB_CHANNELS = 3
SUPPORTED_IMAGE_TYPES: frozenset[str] = frozenset({"image/jpeg", "image/png", "image/webp"})
"""The image types an upload or a collected file may have: the one registry that settings, the decoder
and the API read (Milestone 11, D-038)."""


@dataclass(frozen=True, slots=True)
class DecodedImage:
    width: int
    height: int
    rgb: bytes

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise DomainError("image dimensions must be positive")
        if len(self.rgb) != self.width * self.height * RGB_CHANNELS:
            raise DomainError("rgb buffer length does not match width * height * 3")


@dataclass(frozen=True, slots=True)
class StoredImage:
    """A metadata-free image written to the store; ``sha256`` and ``image_id`` describe the stored bytes."""

    image_id: str
    sha256: str
    path: Path
    width: int
    height: int
    phash: str
    mime: str
