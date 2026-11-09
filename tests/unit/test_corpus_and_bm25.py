"""Corpus chunking (domain), BM25 retrieval (adapter) and the on-disk corpus round trip."""

from __future__ import annotations

from pathlib import Path

from eye_of_ra.adapters.bm25 import Bm25Retriever, tokenize
from eye_of_ra.adapters.corpus import read_corpus, write_corpus
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.corpus import SourceDocument, chunk_document
from tests import fakes


def _document(text: str) -> SourceDocument:
    return SourceDocument(
        title="Synthetic Temple",
        doc_id="wiki:Synthetic Temple@42",
        revision_id=42,
        url="https://example.invalid/wiki?oldid=42",
        text=text,
        license="CC-BY-SA-4.0",
        attribution_text="Synthetic contributors, CC BY-SA 4.0",
        retrieved_at="2026-11-09T00:00:00Z",
    )


def test_chunking_skips_reference_sections_and_keeps_provenance() -> None:
    body = "The temple was built in antiquity. " * 20
    references = "== References ==\nCitation one.\nCitation two."
    text = f"{body}\n\n== History ==\n{body}\n\n{references}\n\n== See also ==\nOther."
    chunks = chunk_document(_document(text), "lm_x")
    assert chunks
    assert all("Citation" not in chunk.text and "Other." not in chunk.text for chunk in chunks)
    assert [chunk.position for chunk in chunks] == list(range(len(chunks)))
    assert all(
        chunk.attribution_text.endswith("CC BY-SA 4.0") and chunk.source_url.endswith("oldid=42")
        for chunk in chunks
    )
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)


def test_short_document_becomes_a_single_chunk_and_ids_are_stable() -> None:
    first = chunk_document(_document("A short note about a temple."), "lm_x")
    second = chunk_document(_document("A short note about a temple."), "lm_x")
    assert len(first) == 1
    assert first[0].chunk_id == second[0].chunk_id


def test_bm25_filters_by_landmark_and_ranks_matching_chunk_first() -> None:
    chunks = [
        fakes.chunk("lm_a", 0, "The fortress guards the harbour entrance."),
        fakes.chunk("lm_a", 1, "The lighthouse once stood here; the fortress reused its stones."),
        fakes.chunk("lm_b", 0, "The fortress of another city."),
    ]
    retriever = Bm25Retriever(chunks)
    hits = retriever.search("lighthouse stones", ["lm_a"], k=5)
    assert [hit.chunk_id for hit in hits] == [chunks[1].chunk_id]
    assert retriever.search("fortress", ["lm_b"], k=5)[0].landmark_id == "lm_b"
    assert retriever.search("zebra", ["lm_a"], k=5) == []
    assert [hit.position for hit in retriever.overview("lm_a", k=5)] == [0, 1]


def test_tokenizer_drops_stopwords_and_punctuation() -> None:
    assert tokenize("The Temple, of Isis!") == ["temple", "isis"]


def test_corpus_round_trip(tmp_path: Path) -> None:
    document = _document("Body text for the synthetic temple. " * 5)
    chunks = chunk_document(document, "lm_x")
    meta = {"slice_id": "slice-test", "licenses": {"CC-BY-SA-4.0": {"chunks": len(chunks)}}, "documents": []}
    write_corpus(tmp_path, chunks, meta, AliasTable([]))
    loaded = read_corpus(tmp_path)
    assert loaded == chunks
    written = (tmp_path / "corpus.json").read_text(encoding="utf-8")
    assert "CC-BY-SA-4.0" in written and "slice-test" in written
