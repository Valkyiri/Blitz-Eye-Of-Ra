"""BM25 lexical retrieval over corpus chunks, filtered by landmark id (slice baseline, D-023)."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

from eye_of_ra.domain.corpus import CorpusChunk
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
    def __init__(self, chunks: Sequence[CorpusChunk], k1: float = 1.5, b: float = 0.75) -> None:
        self._chunks = list(chunks)
        self._k1 = k1
        self._b = b
        self._tokens = [tokenize(chunk.text) for chunk in self._chunks]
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
        query_terms = tokenize(query)
        scored: list[tuple[float, int]] = []
        for index, chunk in enumerate(self._chunks):
            if chunk.landmark_id not in allowed:
                continue
            score = self._score(query_terms, index)
            if score > 0:
                scored.append((score, index))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [self._chunks[index].as_evidence(score) for score, index in scored[:k]]

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        ordered = sorted(
            (chunk for chunk in self._chunks if chunk.landmark_id == landmark_id),
            key=lambda chunk: chunk.position,
        )
        return [chunk.as_evidence(0.0) for chunk in ordered[:k]]

    def _score(self, query_terms: Sequence[str], index: int) -> float:
        counts = Counter(self._tokens[index])
        length_norm = self._k1 * (1 - self._b + self._b * self._lengths[index] / (self._avg_length or 1.0))
        score = 0.0
        for term in query_terms:
            frequency = counts.get(term, 0)
            if frequency == 0:
                continue
            score += self._idf.get(term, 0.0) * frequency * (self._k1 + 1) / (frequency + length_norm)
        return score
