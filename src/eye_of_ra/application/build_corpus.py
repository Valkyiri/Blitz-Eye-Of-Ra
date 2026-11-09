"""Use case: fetch one provenanced document per slice landmark and chunk it (ARCHITECTURE.md §5.4)."""

from __future__ import annotations

from eye_of_ra.domain.corpus import CorpusChunk, SourceDocument, chunk_document
from eye_of_ra.domain.ports import DocumentSource
from eye_of_ra.domain.slice import SliceSpec


def build_corpus(
    spec: SliceSpec, documents: DocumentSource
) -> tuple[list[CorpusChunk], list[SourceDocument]]:
    chunks: list[CorpusChunk] = []
    fetched: list[SourceDocument] = []
    for landmark in spec.landmarks:
        document = documents.fetch_document(landmark.wikipedia_title)
        fetched.append(document)
        chunks.extend(chunk_document(document, landmark.landmark_id))
    return chunks, fetched
