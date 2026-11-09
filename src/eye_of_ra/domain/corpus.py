"""Text corpus values (ARCHITECTURE.md §5.4, FR-5): provenanced source documents, the section-aware chunker
with landmark scoping, and near-duplicate detection.

A *source specification* says where a document comes from, which landmark it serves and how far its text may
be trusted to be about that landmark (``SourceScope``). ``LANDMARK`` documents are about the identity itself,
``SITE`` documents describe the physical site that may hold several identities, and ``MENTION`` documents are
about something else (a pharaoh, a neighbouring monument) so only paragraphs that name the landmark are kept.
Chunk identifiers are stable per document revision and position; every chunk carries its section path, scope,
source kind and the provenance of its document.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.evidence import TextEvidence
from eye_of_ra.domain.text_normalization import contains_phrase, normalize_text, tokenize

_SKIP_SECTIONS: Final = re.compile(
    r"^(see also|references|external links|further reading|notes|gallery|bibliography|citations|sources|"
    r"footnotes|go next|connect|cope|stay safe|stay healthy|respect)$",
    re.IGNORECASE,
)
_HEADING: Final = re.compile(r"^(={2,6})\s*(.+?)\s*\1$")
_LEVEL_TOP: Final = 2
TARGET_CHARS: Final = 900
MAX_CHARS: Final = 1400
MIN_CHARS: Final = 200
LEAD_SECTION: Final = "Lead"
_MIN_HEADING_WORDS: Final = 2
_SHINGLE: Final = 5
NEAR_DUPLICATE_JACCARD: Final = 0.8
_SENTENCE_END: Final = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


class SourceKind(StrEnum):
    WIKIPEDIA = "wikipedia"
    WIKIVOYAGE = "wikivoyage"
    WIKIDATA = "wikidata"


class SourceScope(StrEnum):
    LANDMARK = "landmark"
    SITE = "site"
    MENTION = "mention"

    @property
    def rank(self) -> int:
        return _SCOPE_RANK[self]


_SCOPE_RANK: Final = {SourceScope.LANDMARK: 0, SourceScope.SITE: 1, SourceScope.MENTION: 2}


class SourceError(DomainError):
    """A source could not be used; the build records the failure and never substitutes other text."""


class SourceUnavailableError(SourceError):
    """The source could not be fetched (network, missing page, malformed response)."""


class SourceIneligibleError(SourceError):
    """The source's declared license is not admissible under data/DATASET_PROTOCOL.md §2.1."""


@dataclass(frozen=True, slots=True)
class SourceSpec:
    """Where a document comes from and how its text relates to one landmark. The locator is a page title or
    entity id passed to an API; it is never used as a filesystem path (corpus directories derive from the
    slice id), so wiki titles with ``/`` such as ``Cairo/Giza`` are valid."""

    kind: SourceKind
    locator: str
    landmark_id: str
    scope: SourceScope = SourceScope.LANDMARK
    note: str = ""

    def __post_init__(self) -> None:
        if not self.locator.strip() or self.locator != self.locator.strip():
            raise DomainError("a source specification needs a trimmed locator (page title or entity id)")
        if any(ord(ch) < 32 for ch in self.locator):  # noqa: PLR2004 - ASCII control range
            raise DomainError(f"source locator {self.locator!r} contains control characters")

    @property
    def key(self) -> str:
        return f"{self.kind.value}:{self.locator}"


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """A provenanced source text: title, immutable revision, permalink, publisher, license and retrieval
    time. ``aliases`` carries (alias, lang) pairs a structured source (Wikidata) contributes."""

    title: str
    doc_id: str
    revision_id: int
    url: str
    text: str
    license: str
    attribution_text: str
    retrieved_at: str
    lang: str = "en"
    publisher: str = "Wikipedia"
    license_url: str = ""
    kind: SourceKind = SourceKind.WIKIPEDIA
    aliases: tuple[tuple[str, str], ...] = ()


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
    section: str = LEAD_SECTION
    scope: str = SourceScope.LANDMARK.value
    kind: str = SourceKind.WIKIPEDIA.value

    def as_evidence(self, score: float, support: float | None = None) -> TextEvidence:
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
            section=self.section,
            scope=self.scope,
            support=support,
        )


@dataclass(frozen=True, slots=True)
class DuplicateChunk:
    chunk_id: str
    duplicate_of: str
    similarity: float


def chunk_document(
    document: SourceDocument,
    landmark_id: str,
    scope: SourceScope = SourceScope.LANDMARK,
    aliases: Sequence[str] = (),
    excluded_phrases: Sequence[str] = (),
) -> list[CorpusChunk]:
    """Section-aware chunks of roughly ``TARGET_CHARS`` characters (never above ``MAX_CHARS``).

    Units are the document's lines (paragraphs and list or listing entries); over-long units are split at
    sentence boundaries. Reference-like sections are skipped; a chunk never spans two sections once it holds
    at least ``MIN_CHARS``. ``MENTION`` documents keep only units that name the landmark (``aliases``), and
    ``SITE`` or ``MENTION`` documents drop units whose section heading names another registry landmark
    (``excluded_phrases``), so text about other monuments never enters this landmark's evidence.
    """
    if scope is SourceScope.MENTION and not aliases:
        raise DomainError("a MENTION-scoped document needs the landmark's aliases to select paragraphs")
    pieces: list[tuple[str, str]] = []
    current = ""
    current_section = LEAD_SECTION
    for section, unit in _paragraphs(document.text):
        if scope is SourceScope.MENTION and not any(contains_phrase(unit, alias) for alias in aliases):
            continue
        if scope is not SourceScope.LANDMARK and heading_names_other(section, excluded_phrases):
            continue
        for paragraph in split_long_text(unit):
            if current and section != current_section and len(current) >= MIN_CHARS:
                pieces.append((current_section, current))
                current = ""
            if not current:
                current_section = section
            candidate = f"{current}\n\n{paragraph}".strip() if current else paragraph
            if len(candidate) > MAX_CHARS and current:
                pieces.append((current_section, current))
                current, current_section = paragraph, section
            else:
                current = candidate
            if len(current) >= TARGET_CHARS:
                pieces.append((current_section, current))
                current = ""
    if len(current) >= MIN_CHARS or (current and not pieces):
        pieces.append((current_section, current))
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
            section=section,
            scope=scope.value,
            kind=document.kind.value,
        )
        for position, (section, text) in enumerate(pieces)
    ]


def heading_names_other(section: str, excluded_phrases: Sequence[str]) -> bool:
    """True when the section path contains another landmark's alias, or when its last heading (two words
    or more) is itself part of such an alias (``Small Temple`` inside ``Small Temple of Abu Simbel``)."""
    leaf = section.rsplit("/", 1)[-1]
    leaf_is_specific = len(leaf.split()) >= _MIN_HEADING_WORDS
    return any(
        contains_phrase(section, phrase) or (leaf_is_specific and contains_phrase(phrase, leaf))
        for phrase in excluded_phrases
    )


def split_long_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Split one unit longer than ``max_chars`` at sentence boundaries into pieces at most ``max_chars``
    long (a single sentence longer than that stays whole)."""
    if len(text) <= max_chars:
        return [text]
    pieces: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(text):
        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) > max_chars and current:
            pieces.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def _paragraphs(text: str) -> list[tuple[str, str]]:
    """(section path, unit) pairs, one unit per non-empty line (a paragraph, a list item or a guide listing);
    the path joins the level-2 and deeper headings with ``/``."""
    units: list[tuple[str, str]] = []
    path: list[str] = []
    skipping = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        heading = _HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            path = [*path[: max(0, level - _LEVEL_TOP)], heading.group(2)]
            skipping = any(_SKIP_SECTIONS.match(part) for part in path)
            continue
        if skipping:
            continue
        units.append(("/".join(path) or LEAD_SECTION, " ".join(line.split())))
    return units


def overview_order(chunks: Iterable[CorpusChunk], landmark_id: str) -> list[CorpusChunk]:
    """A landmark's chunks in reading order for the default overview: landmark-scoped documents before site
    and mention documents, encyclopaedic articles before guides and structured records, then by document and
    position."""
    kind_rank = {SourceKind.WIKIPEDIA.value: 0, SourceKind.WIKIVOYAGE.value: 1, SourceKind.WIKIDATA.value: 2}
    return sorted(
        (chunk for chunk in chunks if chunk.landmark_id == landmark_id),
        key=lambda chunk: (
            SourceScope(chunk.scope).rank,
            kind_rank.get(chunk.kind, len(kind_rank)),
            chunk.doc_id,
            chunk.position,
        ),
    )


def deduplicate_chunks(
    chunks: Iterable[CorpusChunk], threshold: float = NEAR_DUPLICATE_JACCARD
) -> tuple[list[CorpusChunk], list[DuplicateChunk]]:
    """Drop chunks whose normalised text repeats an earlier chunk exactly or by word-shingle Jaccard at or
    above ``threshold``. Chunks of narrower scope win (landmark before site before mention), then input
    order."""
    ordered = sorted(enumerate(chunks), key=lambda item: (SourceScope(item[1].scope).rank, item[0]))
    kept: list[tuple[int, CorpusChunk, frozenset[str], str]] = []
    duplicates: list[DuplicateChunk] = []
    for index, chunk in ordered:
        normalized = normalize_text(chunk.text)
        shingles = _shingles(chunk.text)
        match: tuple[str, float] | None = None
        for _, other, other_shingles, other_normalized in kept:
            if normalized == other_normalized:
                match = (other.chunk_id, 1.0)
                break
            similarity = _jaccard(shingles, other_shingles)
            if similarity >= threshold:
                match = (other.chunk_id, similarity)
                break
        if match is None:
            kept.append((index, chunk, shingles, normalized))
        else:
            duplicates.append(DuplicateChunk(chunk.chunk_id, match[0], round(match[1], 4)))
    kept.sort(key=lambda item: item[0])
    return [chunk for _, chunk, _, _ in kept], duplicates


def _shingles(text: str) -> frozenset[str]:
    tokens = tokenize(text, stem=False)
    if len(tokens) < _SHINGLE:
        return frozenset({" ".join(tokens)}) if tokens else frozenset()
    return frozenset(" ".join(tokens[i : i + _SHINGLE]) for i in range(len(tokens) - _SHINGLE + 1))


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)
