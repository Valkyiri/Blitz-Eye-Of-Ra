"""On-disk cache for embedding sets: one ``.npz`` per encoder plus a JSON side file with ids and timing."""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from pathlib import Path

import numpy as np

from eye_of_ra.domain.embeddings import EmbeddingSet

_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def embedding_stem(model_id: str) -> str:
    return _SAFE.sub("_", model_id)


def save_embeddings(directory: Path, embeddings: EmbeddingSet) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stem = embedding_stem(embeddings.model_id)
    np.save(directory / f"{stem}.npy", np.asarray(embeddings.vectors, dtype=np.float32))
    meta = {
        "model_id": embeddings.model_id,
        "count": len(embeddings.image_ids),
        "dimension": len(embeddings.vectors[0]) if embeddings.vectors else 0,
        "seconds_per_image": embeddings.seconds_per_image,
        "missing_files": embeddings.missing_files,
        "image_ids": embeddings.image_ids,
    }
    path = directory / f"{stem}.json"
    path.write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return path


def load_embeddings(directory: Path, model_id: str) -> EmbeddingSet:
    stem = embedding_stem(model_id)
    meta = json.loads((directory / f"{stem}.json").read_text(encoding="utf-8"))
    vectors = np.load(directory / f"{stem}.npy")
    return EmbeddingSet(
        model_id=meta["model_id"],
        image_ids=list(meta["image_ids"]),
        vectors=[tuple(row) for row in vectors.tolist()],
        seconds_per_image=meta.get("seconds_per_image"),
        missing_files=list(meta.get("missing_files", [])),
    )


def list_embedding_model_ids(directory: Path) -> list[str]:
    if not directory.exists():
        return []
    return sorted(
        json.loads(path.read_text(encoding="utf-8"))["model_id"] for path in directory.glob("*.json")
    )


def cached_image_ids(directory: Path, model_id: str) -> list[str]:
    """The image ids a cache holds, read from its side file: no vector is loaded."""
    meta = json.loads((directory / f"{embedding_stem(model_id)}.json").read_text(encoding="utf-8"))
    return [str(image_id) for image_id in meta["image_ids"]]


def load_embedding_subset(directory: Path, model_id: str, wanted: Collection[str]) -> EmbeddingSet:
    """The cached vectors of the ``wanted`` images only. The cache holds every admitted image of a dataset,
    the reserved holdout included; an evaluation loads what it may read and nothing else. The array is
    memory-mapped and only the selected rows are copied into memory."""
    stem = embedding_stem(model_id)
    meta = json.loads((directory / f"{stem}.json").read_text(encoding="utf-8"))
    image_ids = [str(image_id) for image_id in meta["image_ids"]]
    rows = [index for index, image_id in enumerate(image_ids) if image_id in wanted]
    mapped = np.load(directory / f"{stem}.npy", mmap_mode="r")
    selected = np.asarray(mapped[rows]) if rows else np.zeros((0, 0), dtype=np.float32)
    return EmbeddingSet(
        model_id=meta["model_id"],
        image_ids=[image_ids[index] for index in rows],
        vectors=[tuple(row) for row in selected.tolist()],
        seconds_per_image=meta.get("seconds_per_image"),
        missing_files=[name for name in meta.get("missing_files", []) if name in wanted],
    )
