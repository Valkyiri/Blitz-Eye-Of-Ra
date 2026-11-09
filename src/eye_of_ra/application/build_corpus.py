"""Use case: build a slice's text corpus from its source catalogue (data/corpus/CORPUS_PROTOCOL.md).

For every landmark of the slice, each catalogued source is fetched through the ``DocumentFetcher`` port,
chunked under its scope (whole document, site document, or only the paragraphs naming the landmark), then the
chunks are de-duplicated and scanned for conflicting measurements and dates. A source that cannot be fetched
or whose license is not admissible is recorded with its error and skipped; nothing is substituted for it.
Structured sources contribute aliases, which are collected before any mention-scoped document is selected.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.claims import Claim, Conflict, extract_claims, find_conflicts
from eye_of_ra.domain.corpus import (
    CorpusChunk,
    DuplicateChunk,
    SourceDocument,
    SourceError,
    SourceIneligibleError,
    SourceKind,
    SourceScope,
    SourceSpec,
    chunk_document,
    deduplicate_chunks,
)
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.ports import DocumentFetcher
from eye_of_ra.domain.slice import SliceSpec

STATUS_OK: Final = "ok"
STATUS_UNAVAILABLE: Final = "unavailable"
STATUS_INELIGIBLE: Final = "ineligible"
_FETCH_ORDER: Final = {SourceKind.WIKIDATA: 0, SourceKind.WIKIPEDIA: 1, SourceKind.WIKIVOYAGE: 2}


@dataclass(frozen=True, slots=True)
class SourceStatus:
    source: SourceSpec
    status: str
    doc_id: str | None = None
    revision_id: int | None = None
    chunks: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.source.kind.value,
            "locator": self.source.locator,
            "landmark_id": self.source.landmark_id,
            "scope": self.source.scope.value,
            "note": self.source.note,
            "status": self.status,
            "doc_id": self.doc_id,
            "revision_id": self.revision_id,
            "chunks": self.chunks,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class CorpusBuild:
    slice_id: str
    chunks: tuple[CorpusChunk, ...]
    documents: tuple[SourceDocument, ...]
    statuses: tuple[SourceStatus, ...]
    duplicates: tuple[DuplicateChunk, ...]
    claims: tuple[Claim, ...]
    conflicts: tuple[Conflict, ...]
    aliases: AliasTable
    built_at: str

    @property
    def unavailable(self) -> tuple[SourceStatus, ...]:
        return tuple(status for status in self.statuses if status.status != STATUS_OK)


def sources_for_slice(spec: SliceSpec, catalogue: Mapping[str, Sequence[SourceSpec]]) -> list[SourceSpec]:
    """The catalogued sources of every slice landmark; a landmark absent from the catalogue falls back to its
    Wikipedia article (the Milestone 4 behaviour)."""
    sources: list[SourceSpec] = []
    for landmark in spec.landmarks:
        listed = catalogue.get(landmark.landmark_id)
        if listed:
            sources.extend(listed)
        else:
            sources.append(SourceSpec(SourceKind.WIKIPEDIA, landmark.wikipedia_title, landmark.landmark_id))
    return sources


def build_corpus(
    slice_id: str, sources: Sequence[SourceSpec], fetcher: DocumentFetcher, base_aliases: AliasTable
) -> CorpusBuild:
    ordered = sorted(
        enumerate(sources), key=lambda item: (item[1].landmark_id, _FETCH_ORDER[item[1].kind], item[0])
    )
    extra_aliases: list[Alias] = []
    documents: list[SourceDocument] = []
    statuses: list[SourceStatus] = []
    raw_chunks: list[CorpusChunk] = []
    for _, source in ordered:
        try:
            document = fetcher.fetch(source)
        except SourceIneligibleError as exc:
            statuses.append(SourceStatus(source, STATUS_INELIGIBLE, error=str(exc)))
            continue
        except SourceError as exc:
            statuses.append(SourceStatus(source, STATUS_UNAVAILABLE, error=str(exc)))
            continue
        for text, lang in document.aliases:
            try:
                extra_aliases.append(
                    Alias(source.landmark_id, text, lang, f"{source.kind.value}:{source.locator}")
                )
            except DomainError:
                continue  # too short to match safely; the alias table never holds it
        table = base_aliases.extend(extra_aliases)
        aliases = table.for_landmark(source.landmark_id)
        excluded = [alias.text for alias in table.aliases if alias.landmark_id != source.landmark_id]
        chunks = chunk_document(document, source.landmark_id, source.scope, aliases, excluded)
        documents.append(document)
        statuses.append(
            SourceStatus(source, STATUS_OK, document.doc_id, document.revision_id, chunks=len(chunks))
        )
        raw_chunks.extend(chunks)
    kept, duplicates = deduplicate_chunks(raw_chunks)
    claims = tuple(claim for chunk in kept for claim in extract_claims(chunk))
    conflicts = tuple(find_conflicts(claims))
    return CorpusBuild(
        slice_id=slice_id,
        chunks=tuple(kept),
        documents=tuple(documents),
        statuses=tuple(statuses),
        duplicates=tuple(duplicates),
        claims=claims,
        conflicts=conflicts,
        aliases=base_aliases.extend(extra_aliases),
        built_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )


def corpus_metadata(build: CorpusBuild) -> dict[str, Any]:
    """The ``corpus.json`` content: provenance per document, source statuses, duplicates, conflicts and the
    license summary (per license: chunk count, obligations note)."""
    chunk_counts: dict[str, int] = {}
    license_counts: dict[str, int] = {}
    for chunk in build.chunks:
        chunk_counts[chunk.doc_id] = chunk_counts.get(chunk.doc_id, 0) + 1
        license_counts[chunk.license] = license_counts.get(chunk.license, 0) + 1
    return {
        "slice_id": build.slice_id,
        "format_version": 2,
        "built_at": build.built_at,
        "licenses": {
            license_id: {
                "chunks": count,
                "note": (
                    "reciprocal: attribution per chunk, share-alike on derived corpus artifacts (D-Q15)"
                    if license_id.startswith("CC-BY-SA")
                    else "public domain dedication: attribution kept as provenance"
                    if license_id == "CC0-1.0"
                    else "permissive: attribution per chunk"
                ),
            }
            for license_id, count in sorted(license_counts.items())
        },
        "documents": [
            {
                "title": document.title,
                "doc_id": document.doc_id,
                "kind": document.kind.value,
                "publisher": document.publisher,
                "revision_id": document.revision_id,
                "url": document.url,
                "license": document.license,
                "license_url": document.license_url,
                "attribution_text": document.attribution_text,
                "lang": document.lang,
                "retrieved_at": document.retrieved_at,
                "chunks": chunk_counts.get(document.doc_id, 0),
                "landmark_id": next(
                    (s.source.landmark_id for s in build.statuses if s.doc_id == document.doc_id), None
                ),
                "scope": next(
                    (s.source.scope.value for s in build.statuses if s.doc_id == document.doc_id), None
                ),
            }
            for document in build.documents
        ],
        "sources": [status.to_dict() for status in build.statuses],
        "unavailable_sources": [status.to_dict() for status in build.unavailable],
        "duplicates": [
            {"chunk_id": d.chunk_id, "duplicate_of": d.duplicate_of, "similarity": d.similarity}
            for d in build.duplicates
        ],
        "conflicts": [
            {
                "landmark_id": conflict.landmark_id,
                "attribute": conflict.attribute,
                "claims": [
                    {"chunk_id": c.chunk_id, "value": c.value, "unit": c.unit, "snippet": c.snippet}
                    for c in conflict.claims
                ],
            }
            for conflict in build.conflicts
        ],
        "chunk_count": len(build.chunks),
        "scopes": {
            scope.value: sum(1 for chunk in build.chunks if chunk.scope == scope.value)
            for scope in SourceScope
        },
    }
