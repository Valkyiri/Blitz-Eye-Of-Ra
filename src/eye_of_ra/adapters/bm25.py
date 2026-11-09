"""BM25 lexical retrieval over corpus chunks, filtered by landmark id (slice baseline, D-023).

The default ``tokenize`` is the Milestone 4 tokenizer and stays unchanged so the baseline is reproducible;
Milestone 6 variants inject the Unicode-aware tokenizer from ``domain.text_normalization``."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Sequence

from eye_of_ra.domain.corpus import CorpusChunk, overview_order
from eye_of_ra.domain.evidence import TextEvidence

_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    (
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "is", "it",
        "its", "of", "on", "or", "that", "the", "this", "to", "was", "were", "which", "with",
    )
)  # fmt: skip


def tokenize(text: str) -> list[str]:
    return [token for token in _TOKEN.findall(text.lower()) if token not in _STOPWORDS]


class Bm25Retriever:
    def __init__(
        self,
        chunks: Sequence[CorpusChunk],
        k1: float = 1.5,
        b: float = 0.75,
        tokenizer: Callable[[str], list[str]] = tokenize,
        scoped_idf: bool = False,
    ) -> None:
        """``scoped_idf`` computes document frequencies and the average length over the chunks that pass the
        landmark filter instead of the whole corpus: inside one landmark's documents its own name appears
        almost everywhere and then carries no weight, so the question's other terms decide the ranking."""
        self._chunks = list(chunks)
        self._k1 = k1
        self._b = b
        self._tokenize = tokenizer
        self._scoped_idf = scoped_idf
        self._tokens = [tokenizer(chunk.text) for chunk in self._chunks]
        self._lengths = [len(tokens) for tokens in self._tokens]
        self._avg_length = sum(self._lengths) / len(self._lengths) if self._lengths else 0.0
        document_frequency: Counter[str] = Counter()
        for tokens in self._tokens:
            document_frequency.update(set(tokens))
        total = len(self._chunks)
        self._idf = {
            term: math.log(1 + (total - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()
        }

    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
        allowed = set(landmark_ids)
        query_terms = self._tokenize(query)
        indices = [index for index, chunk in enumerate(self._chunks) if chunk.landmark_id in allowed]
        idf, avg_length = (
            self._scoped_statistics(indices, query_terms)
            if self._scoped_idf
            else (self._idf, self._avg_length)
        )
        scored: list[tuple[float, int]] = []
        for index in indices:
            score = self._score(query_terms, index, idf, avg_length)
            if score > 0:
                scored.append((score, index))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [self._chunks[index].as_evidence(score) for score, index in scored[:k]]

    def _scoped_statistics(
        self, indices: Sequence[int], query_terms: Sequence[str]
    ) -> tuple[dict[str, float], float]:
        total = len(indices)
        if total == 0:
            return {}, 0.0
        wanted = set(query_terms)
        frequency: Counter[str] = Counter()
        for index in indices:
            frequency.update(wanted & set(self._tokens[index]))
        idf = {term: math.log(1 + (total - count + 0.5) / (count + 0.5)) for term, count in frequency.items()}
        return idf, sum(self._lengths[index] for index in indices) / total

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        return [chunk.as_evidence(0.0) for chunk in overview_order(self._chunks, landmark_id)[:k]]

    def _score(
        self, query_terms: Sequence[str], index: int, idf: dict[str, float], avg_length: float
    ) -> float:
        counts = Counter(self._tokens[index])
        length_norm = self._k1 * (1 - self._b + self._b * self._lengths[index] / (avg_length or 1.0))
        score = 0.0
        for term in query_terms:
            frequency = counts.get(term, 0)
            if frequency == 0:
                continue
            score += idf.get(term, 0.0) * frequency * (self._k1 + 1) / (frequency + length_norm)
        return score
