"""SYNTHETIC test doubles for the slice pipeline. No network, no model weights, no real photographs.

``ColourEncoder`` embeds an image as its normalised per-quadrant mean colour, so synthetic images drawn in a
landmark's colour cluster together while distractors in other colours stay far away. That is enough to
exercise nearest-neighbour recognition, abstention, retrieval and grounding deterministically.
"""

from __future__ import annotations

import io
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw

from eye_of_ra.domain.corpus import CorpusChunk
from eye_of_ra.domain.evidence import TextEvidence
from eye_of_ra.domain.images import DecodedImage
from eye_of_ra.domain.records import LabelStatus, ViewType
from eye_of_ra.domain.sources import SourceFile, commons_file_page_url

__all__ = ["LabelStatus", "ViewType"]

LANDMARK_COLOURS = {
    "lm_great_sphinx": (210, 60, 40),
    "lm_hatshepsut_temple": (40, 170, 70),
    "lm_abu_simbel_great_temple": (40, 70, 210),
    "lm_qaitbay_citadel": (220, 200, 40),
}
DISTRACTOR_COLOURS = [(120, 120, 120), (200, 40, 200), (40, 200, 200), (20, 20, 20)]


def synthetic_jpeg(colour: tuple[int, int, int], seed: int, size: tuple[int, int] = (640, 480)) -> bytes:
    """A flat-colour photo-like JPEG with seeded speckle so no two images are byte-identical."""
    rng = random.Random(seed)  # noqa: S311 - deterministic test imagery, not a security context
    image = Image.new("RGB", size, colour)
    draw = ImageDraw.Draw(image)
    for _ in range(60):
        x, y = rng.randrange(size[0]), rng.randrange(size[1])
        jitter = tuple(max(0, min(255, channel + rng.randint(-40, 40))) for channel in colour)
        draw.rectangle((x, y, x + rng.randint(4, 30), y + rng.randint(4, 30)), fill=jitter)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def landmark_jpeg(landmark_id: str, seed: int) -> bytes:
    return synthetic_jpeg(LANDMARK_COLOURS[landmark_id], seed)


def distractor_jpeg(seed: int) -> bytes:
    return synthetic_jpeg(DISTRACTOR_COLOURS[seed % len(DISTRACTOR_COLOURS)], seed)


class ColourEncoder:
    """ImageEncoder test double: 12-dim normalised quadrant means."""

    @property
    def model_id(self) -> str:
        return "fake:colour-quadrants"

    def encode(self, images: Sequence[DecodedImage]) -> list[tuple[float, ...]]:
        return [_quadrant_vector(image) for image in images]


def _quadrant_vector(image: DecodedImage) -> tuple[float, ...]:
    pil = Image.frombytes("RGB", (image.width, image.height), image.rgb).resize((16, 16))
    raw = pil.tobytes()
    sums = [0.0] * 12
    for index in range(16 * 16):
        quadrant = (index // 16 >= 8) * 2 + (index % 16 >= 8)
        sums[quadrant * 3] += raw[index * 3]
        sums[quadrant * 3 + 1] += raw[index * 3 + 1]
        sums[quadrant * 3 + 2] += raw[index * 3 + 2]
    norm = sum(value * value for value in sums) ** 0.5 or 1.0
    return tuple(value / norm for value in sums)


class FakeRetriever:
    """TextRetriever test double over in-memory chunks; search matches any query token."""

    def __init__(self, chunks: Sequence[CorpusChunk]) -> None:
        self._chunks = list(chunks)

    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
        tokens = _content_tokens(query)
        hits = [
            chunk
            for chunk in self._chunks
            if chunk.landmark_id in landmark_ids and tokens & _content_tokens(chunk.text)
        ]
        return [chunk.as_evidence(1.0) for chunk in hits[:k]]

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        ordered = sorted((c for c in self._chunks if c.landmark_id == landmark_id), key=lambda c: c.position)
        return [chunk.as_evidence(0.0) for chunk in ordered[:k]]


def _content_tokens(text: str) -> set[str]:
    """Lower-cased words of four or more letters; short function words never count as a match."""
    return {
        token for token in "".join(c if c.isalnum() else " " for c in text.lower()).split() if len(token) >= 4
    }


def chunk(landmark_id: str, position: int, text: str) -> CorpusChunk:
    return CorpusChunk(
        chunk_id=f"chk_{landmark_id[3:9]}{position:02d}",
        doc_id=f"wiki:{landmark_id}@1",
        landmark_id=landmark_id,
        position=position,
        text=text,
        source_url=f"https://example.invalid/{landmark_id}",
        license="CC-BY-SA-4.0",
        attribution_text=f"Synthetic contributors, {landmark_id}, CC BY-SA 4.0",
    )


def source_file(
    title: str,
    *,
    license_raw: str = "CC BY-SA 4.0",
    artist: str | None = "Synthetic Photographer",
    width: int = 1600,
    height: int = 1200,
    mime: str = "image/jpeg",
    sha1: str | None = None,
    date_original: str | None = "2023-05-04 10:00:00",
    uploader: str = "SynthUploader",
) -> SourceFile:
    return SourceFile(
        title=title,
        page_id=abs(hash(title)) % 100000,
        page_url=commons_file_page_url(title),
        download_url=f"https://upload.invalid/{title.replace(' ', '_')}",
        width=width,
        height=height,
        mime=mime,
        sha1=sha1 or f"sha1-{title}",
        uploader=uploader,
        upload_timestamp="2024-02-03T04:05:06Z",
        license_raw=license_raw,
        license_url=None,
        artist=artist,
        date_original=date_original,
        categories=(),
    )


@dataclass
class FakeFileSource:
    """FileSource test double: canned listings per category and canned bytes per download URL."""

    listings: dict[str, list[SourceFile]]
    payloads: dict[str, bytes]
    failures: set[str] = field(default_factory=set)
    calls: list[tuple[str, int]] = field(default_factory=list)

    def list_category_files(self, category: str, limit: int) -> list[SourceFile]:
        self.calls.append((category, limit))
        return self.listings.get(category, [])[:limit]

    def download(self, url: str) -> bytes:
        if url in self.failures:
            raise RuntimeError(f"synthetic download failure for {url}")
        return self.payloads[url]


def listing_for(files: Sequence[SourceFile], payload_for: Any) -> tuple[list[SourceFile], dict[str, bytes]]:
    return list(files), {file.download_url: payload_for(file) for file in files}
