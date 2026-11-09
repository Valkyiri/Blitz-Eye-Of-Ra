"""Milestone 6 retrieval variants behind the ``TextRetriever`` port (ARCHITECTURE.md §5.4, D-016).

``bm25``        the Milestone 4 baseline (unchanged tokenizer);
``bm25_norm``   BM25 with Unicode normalisation, diacritic folding, Arabic letter normalisation, apostrophe
                joining and conservative plural stemming;
``bm25_scoped`` ``bm25_norm`` with IDF and length statistics computed inside the landmark filter, so the
                landmark's own name stops dominating the ranking;
``bm25_alias``  ``bm25_scoped`` with alias expansion used only as a fallback when the plain query matches
                nothing (for example a question in Arabic against an English corpus);
``char_ngram``  character n-gram TF-IDF, robust to transliteration variants the lexical tokens miss;
``hybrid``      reciprocal-rank fusion of ``bm25_alias`` and ``char_ngram``.

No model weights, no network: every variant is deterministic and runs offline once the corpus exists.
"""

from __future__ import annotations

import dataclasses
import math
from collections import Counter
from collections.abc import Sequence
from typing import Final

from eye_of_ra.adapters.bm25 import Bm25Retriever
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.corpus import CorpusChunk, overview_order
from eye_of_ra.domain.evidence import TextEvidence
from eye_of_ra.domain.ports import TextRetriever
from eye_of_ra.domain.text_normalization import char_ngrams, tokenize

RETRIEVER_NAMES: Final = ("bm25", "bm25_norm", "bm25_scoped", "bm25_alias", "char_ngram", "hybrid")
DEFAULT_RETRIEVER: Final = "hybrid"
_RRF_K: Final = 60
_FUSION_DEPTH: Final = 20


class CharNgramRetriever:
    """TF-IDF cosine similarity over padded character 3- and 4-grams, filtered by landmark id."""

    def __init__(self, chunks: Sequence[CorpusChunk], sizes: Sequence[int] = (3, 4)) -> None:
        self._chunks = list(chunks)
        self._sizes = tuple(sizes)
        counts = [Counter(char_ngrams(chunk.text, self._sizes)) for chunk in self._chunks]
        document_frequency: Counter[str] = Counter()
        for grams in counts:
            document_frequency.update(grams.keys())
        total = len(self._chunks)
        self._idf = {
            gram: math.log(1 + (total - frequency + 0.5) / (frequency + 0.5))
            for gram, frequency in document_frequency.items()
        }
        self._vectors = [self._weighted(grams) for grams in counts]

    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
        allowed = set(landmark_ids)
        query_vector = self._weighted(Counter(char_ngrams(query, self._sizes)))
        if not query_vector:
            return []
        scored: list[tuple[float, int]] = []
        for index, chunk in enumerate(self._chunks):
            if chunk.landmark_id not in allowed:
                continue
            score = _cosine(query_vector, self._vectors[index])
            if score > 0:
                scored.append((score, index))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [self._chunks[index].as_evidence(score) for score, index in scored[:k]]

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        return [chunk.as_evidence(0.0) for chunk in overview_order(self._chunks, landmark_id)[:k]]

    def _weighted(self, grams: Counter[str]) -> dict[str, float]:
        vector = {
            gram: (1 + math.log(count)) * self._idf[gram]
            for gram, count in grams.items()
            if gram in self._idf
        }
        norm = math.sqrt(sum(weight * weight for weight in vector.values()))
        return {gram: weight / norm for gram, weight in vector.items()} if norm else {}


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    if len(left) > len(right):
        left, right = right, left
    return sum(weight * right.get(gram, 0.0) for gram, weight in left.items())


class ExpandingRetriever:
    """Fallback alias expansion: the plain query is tried first; only when it matches nothing are the aliases
    of the searched landmarks appended and the search repeated. Unconditional expansion floods the query
    with landmark-name terms and ranks name-heavy passages first (measured in Milestone 6)."""

    def __init__(self, inner: TextRetriever, aliases: AliasTable) -> None:
        self._inner = inner
        self._aliases = aliases

    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
        hits = self._inner.search(query, landmark_ids, k)
        if hits:
            return hits
        expanded = self._aliases.expand(query, landmark_ids)
        return self._inner.search(expanded, landmark_ids, k) if expanded != query else []

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        return self._inner.overview(landmark_id, k)


class HybridRetriever:
    """Reciprocal-rank fusion of several retrievers: score = sum over components of 1 / (K + rank)."""

    def __init__(
        self, components: Sequence[TextRetriever], rrf_k: int = _RRF_K, depth: int = _FUSION_DEPTH
    ) -> None:
        if not components:
            raise ValueError("a hybrid retriever needs at least one component")
        self._components = list(components)
        self._rrf_k = rrf_k
        self._depth = depth

    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
        fused: dict[str, float] = {}
        first_seen: dict[str, TextEvidence] = {}
        order: dict[str, tuple[int, int]] = {}
        for component_index, component in enumerate(self._components):
            for rank, hit in enumerate(component.search(query, landmark_ids, max(k, self._depth)), start=1):
                fused[hit.chunk_id] = fused.get(hit.chunk_id, 0.0) + 1.0 / (self._rrf_k + rank)
                first_seen.setdefault(hit.chunk_id, hit)
                order.setdefault(hit.chunk_id, (component_index, rank))
        ranked = sorted(fused, key=lambda chunk_id: (-fused[chunk_id], order[chunk_id]))
        return [dataclasses.replace(first_seen[cid], score=round(fused[cid], 6)) for cid in ranked[:k]]

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        return self._components[0].overview(landmark_id, k)


def make_text_retriever(
    name: str, chunks: Sequence[CorpusChunk], aliases: AliasTable | None
) -> TextRetriever:
    """Build a named variant; alias-dependent variants need an alias table."""
    if name == "bm25":
        return Bm25Retriever(chunks)
    if name == "bm25_norm":
        return Bm25Retriever(chunks, tokenizer=tokenize)
    if name == "char_ngram":
        return CharNgramRetriever(chunks)
    scoped = Bm25Retriever(chunks, tokenizer=tokenize, scoped_idf=True)
    if name == "bm25_scoped":
        return scoped
    if name not in {"bm25_alias", "hybrid"}:
        raise ValueError(f"unknown text retriever {name!r}; choose one of {', '.join(RETRIEVER_NAMES)}")
    if aliases is None:
        raise ValueError(f"retriever {name!r} needs an alias table")
    expanded = ExpandingRetriever(scoped, aliases)
    if name == "bm25_alias":
        return expanded
    return HybridRetriever([expanded, CharNgramRetriever(chunks)])
