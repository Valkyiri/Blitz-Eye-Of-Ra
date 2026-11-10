"""Exact cosine-similarity gallery index over a small set of L2-normalised embeddings (ARCHITECTURE §5.3)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from eye_of_ra.domain.recognition import GalleryHit

_VECTORS = "gallery_vectors.npy"
_META = "gallery_meta.json"
_MATRIX_RANK = 2


class NumpyGalleryIndex:
    def __init__(
        self, vectors: np.ndarray, image_ids: Sequence[str], landmark_ids: Sequence[str], model_id: str
    ) -> None:
        if (
            vectors.ndim != _MATRIX_RANK
            or vectors.shape[0] != len(image_ids)
            or len(image_ids) != len(landmark_ids)
        ):
            raise ValueError("vectors, image_ids and landmark_ids must align")
        self._vectors = vectors.astype(np.float32)
        self._image_ids = list(image_ids)
        self._landmark_ids = list(landmark_ids)
        self._positions = {image_id: index for index, image_id in enumerate(self._image_ids)}
        self.model_id = model_id

    @property
    def size(self) -> int:
        return len(self._image_ids)

    @property
    def dimension(self) -> int:
        return int(self._vectors.shape[1]) if self.size else 0

    @property
    def vectors(self) -> list[tuple[float, ...]]:
        return [tuple(row) for row in self._vectors.tolist()]

    @property
    def image_ids(self) -> list[str]:
        return list(self._image_ids)

    @property
    def landmark_ids(self) -> list[str]:
        return list(self._landmark_ids)

    def search(self, vector: Sequence[float], k: int) -> list[GalleryHit]:
        if self.size == 0:
            return []
        query = np.asarray(vector, dtype=np.float32)
        similarities = self._vectors @ query
        top = np.argsort(-similarities, kind="stable")[: max(1, k)]
        return [GalleryHit(self._image_ids[i], self._landmark_ids[i], float(similarities[i])) for i in top]

    def vector_of(self, image_id: str) -> tuple[float, ...] | None:
        """The stored embedding of one gallery image, or ``None`` when the id is not in the index."""
        position = self._positions.get(image_id)
        if position is None:
            return None
        return tuple(float(value) for value in self._vectors[position].tolist())

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        np.save(directory / _VECTORS, self._vectors)
        meta = {
            "model_id": self.model_id,
            "count": self.size,
            "dimension": self.dimension,
            "image_ids": self._image_ids,
            "landmark_ids": self._landmark_ids,
        }
        (directory / _META).write_text(json.dumps(meta, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path) -> NumpyGalleryIndex:
        meta = json.loads((directory / _META).read_text(encoding="utf-8"))
        vectors = np.load(directory / _VECTORS)
        return cls(vectors, meta["image_ids"], meta["landmark_ids"], meta["model_id"])
