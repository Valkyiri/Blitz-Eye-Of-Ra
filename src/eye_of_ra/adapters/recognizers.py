"""Recognizers over frozen embeddings (ARCHITECTURE.md §5.1 options B and D-light), NumPy implementations of
the domain ``Recognizer`` port: nearest neighbour (the Milestone 4 baseline), identity prototypes, top-k
mean aggregation and a multinomial linear probe. All work on L2-normalised vectors; fitting is cheap
enough to run inside a test."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import numpy as np

_EPSILON: Final = 1e-12


class _CosineRecognizer:
    score_floor: float = -1.0

    def __init__(self) -> None:
        self._matrix = np.zeros((0, 0), dtype=np.float32)
        self._labels: list[str] = []
        self._identities: list[str] = []

    def fit(self, vectors: Sequence[Sequence[float]], landmark_ids: Sequence[str]) -> None:
        if len(vectors) != len(landmark_ids) or not vectors:
            raise ValueError("vectors and landmark_ids must align and be non-empty")
        self._matrix = _normalise(np.asarray(vectors, dtype=np.float32))
        self._labels = list(landmark_ids)
        self._identities = sorted(set(landmark_ids))

    def _similarities(self, vector: Sequence[float]) -> np.ndarray:
        query = _normalise(np.asarray(vector, dtype=np.float32)[None, :])[0]
        return np.asarray(self._matrix @ query, dtype=np.float32)


class NearestNeighbourRecognizer(_CosineRecognizer):
    """Identity score = best cosine similarity among its gallery images (1-NN per identity, baseline)."""

    name = "nearest_neighbour"

    def scores(self, vector: Sequence[float]) -> dict[str, float]:
        similarities = self._similarities(vector)
        best: dict[str, float] = {}
        for label, value in zip(self._labels, similarities.tolist(), strict=True):
            if value > best.get(label, float("-inf")):
                best[label] = float(value)
        return best


class TopKMeanRecognizer(_CosineRecognizer):
    """Identity score = mean of its k best gallery similarities (k capped by the identity's gallery size)."""

    def __init__(self, k: int = 3) -> None:
        super().__init__()
        if k < 1:
            raise ValueError("k must be positive")
        self.k = k

    @property
    def name(self) -> str:
        return f"top{self.k}_mean"

    def scores(self, vector: Sequence[float]) -> dict[str, float]:
        similarities = self._similarities(vector)
        per_identity: dict[str, list[float]] = {}
        for label, value in zip(self._labels, similarities.tolist(), strict=True):
            per_identity.setdefault(label, []).append(float(value))
        return {
            label: float(np.mean(sorted(values, reverse=True)[: self.k]))
            for label, values in per_identity.items()
        }


class PrototypeRecognizer(_CosineRecognizer):
    """Identity score = cosine similarity to the identity's L2-normalised mean embedding."""

    name = "prototype"

    def fit(self, vectors: Sequence[Sequence[float]], landmark_ids: Sequence[str]) -> None:
        super().fit(vectors, landmark_ids)
        prototypes = [
            self._matrix[[i for i, label in enumerate(self._labels) if label == identity]].mean(axis=0)
            for identity in self._identities
        ]
        self._prototypes = _normalise(np.stack(prototypes).astype(np.float32))

    def scores(self, vector: Sequence[float]) -> dict[str, float]:
        query = _normalise(np.asarray(vector, dtype=np.float32)[None, :])[0]
        return dict(zip(self._identities, (self._prototypes @ query).tolist(), strict=True))


class LinearProbeRecognizer:
    """Multinomial logistic regression on the frozen embeddings (full-batch gradient descent, L2 penalty);
    scores are class probabilities, so ``score_floor`` is 0."""

    name = "linear_probe"
    score_floor: float = 0.0

    def __init__(
        self, l2: float = 1e-3, epochs: int = 300, learning_rate: float = 1.0, seed: int = 0
    ) -> None:
        self.l2, self.epochs, self.learning_rate, self.seed = l2, epochs, learning_rate, seed
        self._identities: list[str] = []
        self._weights = np.zeros((0, 0), dtype=np.float32)
        self._bias = np.zeros(0, dtype=np.float32)

    def fit(self, vectors: Sequence[Sequence[float]], landmark_ids: Sequence[str]) -> None:
        if len(vectors) != len(landmark_ids) or not vectors:
            raise ValueError("vectors and landmark_ids must align and be non-empty")
        features = _normalise(np.asarray(vectors, dtype=np.float64))
        self._identities = sorted(set(landmark_ids))
        index = {identity: i for i, identity in enumerate(self._identities)}
        targets = np.zeros((len(landmark_ids), len(self._identities)))
        targets[np.arange(len(landmark_ids)), [index[label] for label in landmark_ids]] = 1.0
        # Balance identities so a large gallery group does not dominate the probe.
        class_weight = 1.0 / np.maximum(targets.sum(axis=0), 1.0)
        sample_weight = (targets * class_weight).sum(axis=1)
        sample_weight /= sample_weight.sum()
        rng = np.random.default_rng(self.seed)
        weights = rng.normal(scale=0.01, size=(features.shape[1], len(self._identities)))
        bias = np.zeros(len(self._identities))
        for _ in range(self.epochs):
            logits = features @ weights + bias
            logits -= logits.max(axis=1, keepdims=True)
            probabilities = np.exp(logits)
            probabilities /= probabilities.sum(axis=1, keepdims=True)
            gradient = (probabilities - targets) * sample_weight[:, None]
            weights -= self.learning_rate * (features.T @ gradient + self.l2 * weights)
            bias -= self.learning_rate * gradient.sum(axis=0)
        self._weights = weights.astype(np.float32)
        self._bias = bias.astype(np.float32)

    def scores(self, vector: Sequence[float]) -> dict[str, float]:
        query = _normalise(np.asarray(vector, dtype=np.float32)[None, :])[0]
        logits = query @ self._weights + self._bias
        logits -= logits.max()
        probabilities = np.exp(logits)
        probabilities /= probabilities.sum()
        return dict(zip(self._identities, probabilities.tolist(), strict=True))


def make_recognizer(
    name: str,
) -> NearestNeighbourRecognizer | TopKMeanRecognizer | PrototypeRecognizer | LinearProbeRecognizer:
    """Factory used by the CLI; names are the ``name`` values above (top-k as ``top<k>_mean``)."""
    if name == NearestNeighbourRecognizer.name:
        return NearestNeighbourRecognizer()
    if name == PrototypeRecognizer.name:
        return PrototypeRecognizer()
    if name == LinearProbeRecognizer.name:
        return LinearProbeRecognizer()
    if name.startswith("top") and name.endswith("_mean"):
        return TopKMeanRecognizer(int(name[3:-5]))
    raise ValueError(f"unknown recognizer {name!r}")


def _normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return np.asarray(matrix / np.maximum(norms, _EPSILON))
