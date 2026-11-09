"""Retrieval variants behind the TextRetriever port (synthetic chunks, no network)."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from eye_of_ra.adapters.bm25 import Bm25Retriever
from eye_of_ra.adapters.retrievers import (
    RETRIEVER_NAMES,
    CharNgramRetriever,
    ExpandingRetriever,
    HybridRetriever,
    make_text_retriever,
)
from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.evidence import TextEvidence
from eye_of_ra.domain.text_normalization import tokenize
from tests import fakes

CHUNKS = [
    fakes.chunk(
        "lm_q", 0, "Fort Qaitbey was built in 1477 by the Mamluk sultan on the ruins of the lighthouse."
    ),
    fakes.chunk("lm_q", 1, "The citadel houses a small mosque and a maritime museum."),
    fakes.chunk("lm_s", 0, "Ḥatshepsut's temple rises in three terraces against the cliffs."),
    fakes.chunk("lm_s", 1, "The sphinx's temples were never completed by their builders."),
]


class _SpyRetriever:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
        self.queries.append(query)
        return [c.as_evidence(1.0) for c in CHUNKS if c.landmark_id in landmark_ids][:k]

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        return [c.as_evidence(0.0) for c in CHUNKS if c.landmark_id == landmark_id][:k]


def test_normalised_bm25_folds_diacritics_and_possessives_where_the_baseline_cannot() -> None:
    baseline = Bm25Retriever(CHUNKS)
    normalized = Bm25Retriever(CHUNKS, tokenizer=tokenize)
    assert baseline.search("Hatshepsut", ["lm_s"], 5) == []  # the ASCII tokenizer drops the dotted H
    assert normalized.search("Hatshepsut", ["lm_s"], 5)[0].chunk_id == CHUNKS[2].chunk_id
    assert [hit.chunk_id for hit in baseline.search("temple", ["lm_s"], 5)] == [CHUNKS[2].chunk_id]
    assert {hit.chunk_id for hit in normalized.search("temple", ["lm_s"], 5)} == {
        CHUNKS[2].chunk_id,
        CHUNKS[3].chunk_id,
    }  # plural stemming


def test_char_ngram_retriever_matches_transliteration_variants_and_filters_landmarks() -> None:
    retriever = CharNgramRetriever(CHUNKS)
    hits = retriever.search("Qaitbay fort", ["lm_q"], 5)
    assert hits and hits[0].chunk_id == CHUNKS[0].chunk_id and hits[0].score > 0
    assert retriever.search("Qaitbay fort", ["lm_s"], 5) == [] or all(
        hit.landmark_id == "lm_s" for hit in retriever.search("Qaitbay fort", ["lm_s"], 5)
    )
    assert retriever.search("", ["lm_q"], 5) == []
    assert [hit.position for hit in retriever.overview("lm_q", 5)] == [0, 1]


def test_expanding_retriever_expands_only_when_the_plain_query_matches_nothing() -> None:
    table = AliasTable([Alias("lm_q", "Citadel of Qaitbay", "en"), Alias("lm_q", "Fort Qaitbey", "en")])
    spy = _SpyRetriever()
    ExpandingRetriever(spy, table).search("when was it built", ["lm_q"], 3)
    assert spy.queries == ["when was it built"]  # hits found: no expansion

    class _Empty(_SpyRetriever):
        def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
            self.queries.append(query)
            return []

    empty = _Empty()
    assert ExpandingRetriever(empty, table).search("متى بنيت", ["lm_q"], 3) == []
    assert empty.queries == ["متى بنيت", "متى بنيت Citadel of Qaitbay Fort Qaitbey"]
    assert ExpandingRetriever(empty, table).search("anything", ["lm_unknown"], 3) == []
    assert empty.queries[-1] == "anything"  # no aliases to add -> no second search
    assert ExpandingRetriever(spy, table).overview("lm_q", 1)[0].position == 0


def test_scoped_idf_lets_the_question_terms_outrank_the_landmark_name() -> None:
    chunks = [
        fakes.chunk("lm_q", 0, "Qaitbay built it; Qaitbay fortified it; Qaitbay garrisoned it."),
        fakes.chunk("lm_q", 1, "Qaitbay citadel opens daily to visitors."),
        *[fakes.chunk("lm_s", i, f"The sphinx site opens daily, note {i}.") for i in range(6)],
    ]
    plain = Bm25Retriever(chunks, tokenizer=tokenize)
    scoped = Bm25Retriever(chunks, tokenizer=tokenize, scoped_idf=True)
    query = "Qaitbay daily"
    # corpus-wide, "qaitbay" is rare and "daily" common, so the name-heavy chunk wins
    assert plain.search(query, ["lm_q"], 1)[0].chunk_id == chunks[0].chunk_id
    # inside the landmark filter every chunk names Qaitbay, so "daily" decides
    assert scoped.search(query, ["lm_q"], 1)[0].chunk_id == chunks[1].chunk_id
    assert scoped.search("nothing here", ["lm_q"], 1) == [] and scoped.search(query, [], 1) == []


def test_hybrid_fuses_rankings_by_reciprocal_rank_and_keeps_the_landmark_filter() -> None:
    class _Fixed:
        def __init__(self, order: list[int]) -> None:
            self._order = order

        def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
            return [CHUNKS[i].as_evidence(1.0) for i in self._order if CHUNKS[i].landmark_id in landmark_ids]

        def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
            return [CHUNKS[0].as_evidence(0.0)]

    hybrid = HybridRetriever([_Fixed([0, 1, 2, 3]), _Fixed([1, 0, 3, 2])], rrf_k=60)
    hits = hybrid.search("anything", ["lm_q", "lm_s"], 4)
    # chunk 0 and 1 tie on fused score; the tie breaks by first component rank, so chunk 0 leads
    assert [hit.chunk_id for hit in hits] == [
        c.chunk_id for c in (CHUNKS[0], CHUNKS[1], CHUNKS[2], CHUNKS[3])
    ]
    assert hits[0].score == pytest.approx(1 / 61 + 1 / 62, abs=1e-6)
    assert all(hit.landmark_id == "lm_q" for hit in hybrid.search("x", ["lm_q"], 4))
    assert hybrid.overview("lm_q", 1)[0].chunk_id == CHUNKS[0].chunk_id
    with pytest.raises(ValueError, match="at least one"):
        HybridRetriever([])


def test_factory_builds_every_named_variant_and_rejects_unknown_names() -> None:
    table = AliasTable([Alias("lm_q", "Fort Qaitbey", "en")])
    for name in RETRIEVER_NAMES:
        retriever = make_text_retriever(name, CHUNKS, table)
        hits = retriever.search("Qaitbey lighthouse", ["lm_q"], 2)
        assert hits and hits[0].chunk_id == CHUNKS[0].chunk_id, name
    assert make_text_retriever("bm25", CHUNKS, None).search("fort", ["lm_q"], 1)
    assert make_text_retriever("bm25_scoped", CHUNKS, None).search("fort", ["lm_q"], 1)
    assert make_text_retriever("char_ngram", CHUNKS, None).search("fort", ["lm_q"], 1)
    with pytest.raises(ValueError, match="alias table"):
        make_text_retriever("hybrid", CHUNKS, None)
    with pytest.raises(ValueError, match="unknown text retriever"):
        make_text_retriever("dense", CHUNKS, table)
