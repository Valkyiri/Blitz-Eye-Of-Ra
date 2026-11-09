"""Use case: embed every admitted image of a slice once per encoder and keep the vectors, so recognizer and
threshold comparisons run on cached embeddings and the frozen test images are decoded exactly once."""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from typing import Any

from eye_of_ra.domain.embeddings import EmbeddingSet
from eye_of_ra.domain.ports import ImageEncoder, ImageSink
from eye_of_ra.domain.records import RecordStage

_BATCH = 16


def embed_records(
    records: Sequence[dict[str, Any]],
    sink: ImageSink,
    encoder: ImageEncoder,
    known: Mapping[str, Sequence[float]] | None = None,
) -> EmbeddingSet:
    """Embed all admitted records with a stored file, in image-id order, timing the encoder (CPU latency per
    image including decoding from the store). Vectors in ``known`` (an earlier cache for the same encoder)
    are reused, so extending a dataset only encodes the new images."""
    result = EmbeddingSet(model_id=encoder.model_id)
    cached = dict(known or {})
    admitted = sorted(
        (record for record in records if record.get("record_stage") == RecordStage.ADMITTED.value),
        key=lambda record: record["image_id"],
    )
    present = [record for record in admitted if sink.exists(record["image_id"])]
    result.missing_files = [record["image_id"] for record in admitted if not sink.exists(record["image_id"])]
    to_encode = [record for record in present if record["image_id"] not in cached]
    started = time.perf_counter()
    for start in range(0, len(to_encode), _BATCH):
        batch = to_encode[start : start + _BATCH]
        vectors = encoder.encode([sink.load(record["image_id"]) for record in batch])
        for record, vector in zip(batch, vectors, strict=True):
            cached[record["image_id"]] = tuple(vector)
    if to_encode:
        result.seconds_per_image = (time.perf_counter() - started) / len(to_encode)
    for record in present:
        result.image_ids.append(record["image_id"])
        result.vectors.append(tuple(cached[record["image_id"]]))
    return result
