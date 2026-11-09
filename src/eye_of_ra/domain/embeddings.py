"""Cached embeddings of a dataset's admitted images for one encoder (standard library only)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EmbeddingSet:
    model_id: str
    image_ids: list[str] = field(default_factory=list)
    vectors: list[tuple[float, ...]] = field(default_factory=list)
    seconds_per_image: float | None = None
    missing_files: list[str] = field(default_factory=list)

    def as_mapping(self) -> dict[str, tuple[float, ...]]:
        return dict(zip(self.image_ids, self.vectors, strict=True))
