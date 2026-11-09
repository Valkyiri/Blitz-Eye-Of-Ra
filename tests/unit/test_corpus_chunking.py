"""Section-aware chunking with scopes, long-unit splitting, de-duplication and overview order (synthetic)."""

from __future__ import annotations

import pytest

from eye_of_ra.domain.corpus import (
    LEAD_SECTION,
    MAX_CHARS,
    CorpusChunk,
    SourceDocument,
    SourceKind,
    SourceScope,
    SourceSpec,
    chunk_document,
    deduplicate_chunks,
    heading_names_other,
    overview_order,
    split_long_text,
)
from eye_of_ra.domain.errors import DomainError
from tests import fakes


def _document(text: str, kind: SourceKind = SourceKind.WIKIPEDIA) -> SourceDocument:
    return SourceDocument(
        title="Synthetic Site",
        doc_id="wiki:Synthetic Site@7",
        revision_id=7,
        url="https://example.invalid/w/index.php?title=Synthetic_Site&oldid=7",
        text=text,
        license="CC-BY-SA-4.0",
        attribution_text="Synthetic contributors, CC BY-SA 4.0",
        retrieved_at="2026-11-09T00:00:00Z",
        kind=kind,
    )


SENTENCE = "The synthetic fortress guards the harbour and was restored in 1904. "


def test_chunks_carry_section_paths_and_never_cross_sections_once_large_enough() -> None:
    text = (
        f"{SENTENCE * 6}\n\n== History ==\n{SENTENCE * 6}\n\n=== Restoration ===\n{SENTENCE * 4}\n\n"
        f"== References ==\nCitation one.\n"
    )
    chunks = chunk_document(_document(text), "lm_x")
    sections = [chunk.section for chunk in chunks]
    assert sections[0] == LEAD_SECTION
    assert "History" in sections and "History/Restoration" in sections
    assert all("Citation" not in chunk.text for chunk in chunks)
    assert all(len(chunk.text) <= MAX_CHARS for chunk in chunks)
    assert [chunk.position for chunk in chunks] == list(range(len(chunks)))
    assert all(chunk.scope == "landmark" and chunk.kind == "wikipedia" for chunk in chunks)


def test_long_single_paragraph_is_split_at_sentence_boundaries() -> None:
    pieces = split_long_text(SENTENCE * 40, max_chars=300)
    assert all(len(piece) <= 300 for piece in pieces)
    assert " ".join(pieces).split() == (SENTENCE * 40).split()
    assert all(piece.endswith("1904.") for piece in pieces)
    chunks = chunk_document(_document(SENTENCE * 40), "lm_x")
    assert len(chunks) > 1 and all(len(c.text) <= MAX_CHARS for c in chunks)


def test_mention_scope_keeps_only_units_naming_the_landmark() -> None:
    text = (
        "The Lighthouse of Alexandria was one of the Seven Wonders. " * 3
        + "\n\nIts stones were reused for Fort Qaitbey in 1477. "
        + "\n\n== Legacy ==\nThe Pharos inspired many later towers. "
    )
    chunks = chunk_document(_document(text), "lm_q", SourceScope.MENTION, aliases=("Fort Qaitbey",))
    assert len(chunks) == 1
    assert "reused for Fort Qaitbey" in chunks[0].text
    assert "Seven Wonders" not in chunks[0].text
    assert chunks[0].scope == "mention"
    with pytest.raises(DomainError, match="aliases"):
        chunk_document(_document(text), "lm_q", SourceScope.MENTION)


def test_site_scope_drops_sections_whose_heading_names_another_landmark() -> None:
    text = (
        "The site holds two temples. " * 10
        + "\n\n== Great Temple ==\n"
        + "The great temple has four colossi. " * 10
        + "\n\n== Small Temple ==\n"
        + "The small temple belongs to the queen. " * 10
    )
    excluded = ["Small Temple of Abu Simbel", "Temple of Hathor and Nefertari (Small Temple of Abu Simbel)"]
    chunks = chunk_document(_document(text), "lm_great", SourceScope.SITE, excluded_phrases=excluded)
    assert {chunk.section for chunk in chunks} == {LEAD_SECTION, "Great Temple"}
    assert all("queen" not in chunk.text for chunk in chunks)
    assert heading_names_other("Description/Small Temple", excluded)
    assert heading_names_other("Temple", excluded) is False  # one-word heading never excludes
    assert heading_names_other("Pyramids and Sphinx", ["Pyramid of Khafre"]) is False


def test_landmark_scope_keeps_every_section_even_when_a_heading_matches() -> None:
    text = (
        "Lead text about the monument. " * 10 + "\n\n== Small Temple ==\n" + "Context on the neighbour. " * 10
    )
    chunks = chunk_document(_document(text), "lm_x", SourceScope.LANDMARK, excluded_phrases=["Small Temple"])
    assert {chunk.section for chunk in chunks} == {LEAD_SECTION, "Small Temple"}


def test_guide_listings_on_single_lines_are_separate_units() -> None:
    text = (
        "== See ==\n1 Great Pyramid of Giza. 8AM-4PM. Built 146 m high. LE1500.\n"
        "2 Great Sphinx. Walk down from the pyramids to see the Sphinx. LE300.\n"
    )
    chunks = chunk_document(
        _document(text, SourceKind.WIKIVOYAGE), "lm_sphinx", SourceScope.MENTION, aliases=("Great Sphinx",)
    )
    assert len(chunks) == 1
    assert "Pyramid" not in chunks[0].text and chunks[0].section == "See"
    assert chunks[0].kind == "wikivoyage"


def test_chunk_ids_are_stable_for_the_same_revision_and_position() -> None:
    first = chunk_document(_document("A short note about a temple."), "lm_x")
    second = chunk_document(_document("A short note about a temple."), "lm_x")
    assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
    assert first[0].chunk_id.startswith("chk_") and len(first[0].chunk_id) == 16


def test_deduplication_removes_exact_and_near_duplicates_preferring_narrow_scope() -> None:
    base = " ".join(
        f"Sentence {i} about the citadel built by Sultan Qaitbay on Pharos island." for i in range(12)
    )
    near = base.replace("Sentence 11", "Final sentence 11")
    mention = CorpusChunk(
        "chk_m",
        "wiki:Other@1",
        "lm_q",
        0,
        base,
        "https://example.invalid/o",
        "CC-BY-SA-4.0",
        "A",
        scope="mention",
    )
    landmark = CorpusChunk(
        "chk_l", "wiki:Main@1", "lm_q", 0, near, "https://example.invalid/m", "CC-BY-SA-4.0", "A"
    )
    other = CorpusChunk(
        "chk_o",
        "wiki:Main@1",
        "lm_q",
        1,
        "Something entirely different about the harbour and its boats.",
        "https://example.invalid/m",
        "CC-BY-SA-4.0",
        "A",
    )
    kept, duplicates = deduplicate_chunks([mention, landmark, other])
    assert [c.chunk_id for c in kept] == ["chk_l", "chk_o"]
    assert duplicates[0].chunk_id == "chk_m" and duplicates[0].duplicate_of == "chk_l"
    assert duplicates[0].similarity >= 0.8


def test_overview_order_prefers_landmark_articles_then_guides_then_structured() -> None:
    wiki = fakes.chunk("lm_a", 1, "Second paragraph of the article.")
    lead = fakes.chunk("lm_a", 0, "Lead paragraph of the article.")
    guide = CorpusChunk(
        "chk_g",
        "wikivoyage:A@1",
        "lm_a",
        0,
        "Guide listing.",
        "https://example.invalid/g",
        "CC-BY-SA-4.0",
        "A",
        scope="mention",
        kind="wikivoyage",
    )
    data = CorpusChunk(
        "chk_d",
        "wikidata:Q1@1",
        "lm_a",
        0,
        "Wikidata records the height.",
        "https://example.invalid/d",
        "CC0-1.0",
        "A",
        kind="wikidata",
    )
    ordered = overview_order([guide, wiki, data, lead], "lm_a")
    assert [c.chunk_id for c in ordered] == [lead.chunk_id, wiki.chunk_id, "chk_d", "chk_g"]


def test_source_spec_accepts_wiki_titles_with_slashes_but_rejects_control_characters() -> None:
    spec = SourceSpec(SourceKind.WIKIVOYAGE, "Cairo/Giza", "lm_sphinx", SourceScope.MENTION)
    assert spec.key == "wikivoyage:Cairo/Giza"
    with pytest.raises(DomainError):
        SourceSpec(SourceKind.WIKIPEDIA, "Bad\x00Title", "lm_x")
    with pytest.raises(DomainError):
        SourceSpec(SourceKind.WIKIPEDIA, " padded ", "lm_x")
    assert SourceScope.MENTION.rank > SourceScope.SITE.rank > SourceScope.LANDMARK.rank
