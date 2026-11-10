"""Ports: interfaces that need a second implementation or a test double (D-016).

Each has one production adapter and one in-memory test double; nothing else is abstracted.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from eye_of_ra.domain.corpus import SourceDocument, SourceSpec
from eye_of_ra.domain.evidence import TextEvidence
from eye_of_ra.domain.images import DecodedImage, StoredImage
from eye_of_ra.domain.recognition import GalleryHit
from eye_of_ra.domain.sources import SourceFile


class ImageEncoder(Protocol):
    """Frozen encoder: decoded images to L2-normalised embedding vectors."""

    @property
    def model_id(self) -> str: ...

    def encode(self, images: Sequence[DecodedImage]) -> list[tuple[float, ...]]: ...


class GalleryIndex(Protocol):
    """Reference-image index over admitted gallery embeddings."""

    @property
    def size(self) -> int: ...

    @property
    def landmark_ids(self) -> Sequence[str]:
        """The identity of every indexed image, in index order: what the gallery can recognise."""
        ...

    def search(self, vector: Sequence[float], k: int) -> list[GalleryHit]: ...

    def vector_of(self, image_id: str) -> tuple[float, ...] | None: ...


class Recognizer(Protocol):
    """Identity scorer fitted on gallery embeddings: one score per identity, higher = more likely. Scores of
    one recognizer are comparable across identities; ``score_floor`` is the value a missing runner-up takes
    (-1 for cosine similarities, 0 for probabilities)."""

    @property
    def name(self) -> str: ...

    @property
    def score_floor(self) -> float: ...

    def fit(self, vectors: Sequence[Sequence[float]], landmark_ids: Sequence[str]) -> None: ...

    def scores(self, vector: Sequence[float]) -> dict[str, float]: ...


class TextRetriever(Protocol):
    """Passage retrieval restricted to the given landmark ids (ARCHITECTURE.md §5.4 baseline)."""

    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]: ...

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]: ...


class FileSource(Protocol):
    """Lists files of a category with license metadata and downloads one file at a time."""

    def list_category_files(self, category: str, limit: int) -> list[SourceFile]: ...

    def download(self, url: str) -> bytes: ...


class ImageDecoder(Protocol):
    """Validates untrusted bytes and returns pixels plus the sniffed MIME type."""

    def decode(self, data: bytes) -> tuple[DecodedImage, str]: ...


class ImageSink(Protocol):
    """Metadata-free image store addressed by image id."""

    def save(self, decoded: DecodedImage) -> StoredImage: ...

    def load(self, image_id: str) -> DecodedImage: ...

    def exists(self, image_id: str) -> bool: ...


class DocumentFetcher(Protocol):
    """Fetches one provenanced source document described by a ``SourceSpec``. Raises
    ``SourceUnavailableError`` when the source cannot be read and ``SourceIneligibleError`` when its declared
    license is not admissible; it never returns substitute text."""

    def fetch(self, source: SourceSpec) -> SourceDocument: ...
