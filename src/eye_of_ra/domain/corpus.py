"""Text corpus values and the paragraph-based chunker (ARCHITECTURE.md §5.4, FR-5)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.evidence import TextEvidence

_SKIP_SECTIONS = re.compile(
    r"^(see also|references|external links|further reading|notes|gallery|bibliography|citations|sources)$",
    re.IGNORECASE,
)
_HEADING = re.compile(r"^={2,}\s*(.+?)\s*={2,}$")
TARGET_CHARS: Final = 900
MAX_CHARS: Final = 1400
MIN_CHARS: Final = 200


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """A provenanced source text: title, immutable revision, permalink, license and retrieval time."""

    title: str
    doc_id: str
    revision_id: int
    url: str
    text: str
    license: str
    attribution_text: str
    retrieved_at: str
    lang: str = "en"


@dataclass(frozen=True, slots=True)
class CorpusChunk:
    chunk_id: str
    doc_id: str
    landmark_id: str
    position: int
    text: str
    source_url: str
    license: str
    attribution_text: str
    lang: str = "en"

    def as_evidence(self, score: float) -> TextEvidence:
        return TextEvidence(
            chunk_id=self.chunk_id,
            doc_id=self.doc_id,
            landmark_id=self.landmark_id,
            text=self.text,
            source_url=self.source_url,
            license=self.license,
            attribution_text=self.attribution_text,
            lang=self.lang,
            score=score,
            position=self.position,
        )


def chunk_document(document: SourceDocument, landmark_id: str) -> list[CorpusChunk]:
    """Paragraph-based chunks of roughly ``TARGET_CHARS`` characters, skipping reference-like sections."""
    chunks: list[str] = []
    current = ""
    for paragraph in _paragraphs(document.text):
        candidate = f"{current}\n\n{paragraph}".strip() if current else paragraph
        if len(candidate) > MAX_CHARS and current:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
        if len(current) >= TARGET_CHARS:
            chunks.append(current)
            current = ""
    if len(current) >= MIN_CHARS or (current and not chunks):
        chunks.append(current)
    return [
        CorpusChunk(
            chunk_id="chk_" + hashlib.sha256(f"{document.doc_id}:{position}".encode()).hexdigest()[:12],
            doc_id=document.doc_id,
            landmark_id=landmark_id,
            position=position,
            text=text,
            source_url=document.url,
            license=document.license,
            attribution_text=document.attribution_text,
            lang=document.lang,
        )
        for position, text in enumerate(chunks)
    ]


def _paragraphs(text: str) -> list[str]:
    paragraphs: list[str] = []
    skipping = False
    for block in re.split(r"\n\s*\n", text):
        stripped = block.strip()
        if not stripped:
            continue
        lines = stripped.splitlines()
        heading = _HEADING.match(lines[0])
        if heading:
            skipping = bool(_SKIP_SECTIONS.match(heading.group(1)))
            stripped = "\n".join(lines[1:]).strip()
            if skipping or not stripped:
                continue
        if skipping:
            continue
        paragraphs.append(" ".join(stripped.split()))
    return paragraphs
