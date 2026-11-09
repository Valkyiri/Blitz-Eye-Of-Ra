"""Use case: embed the reviewed gallery images with the frozen encoder (ARCHITECTURE.md §5.3 baseline)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from eye_of_ra.domain.ports import ImageEncoder, ImageSink
from eye_of_ra.domain.records import LabelStatus, RecordStage, Split

_BATCH = 16


@dataclass
class GalleryBuild:
    model_id: str
    vectors: list[tuple[float, ...]] = field(default_factory=list)
    image_ids: list[str] = field(default_factory=list)
    landmark_ids: list[str] = field(default_factory=list)
    per_landmark: Counter[str] = field(default_factory=Counter)
    missing_files: list[str] = field(default_factory=list)


def gallery_records(records: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        record
        for record in records
        if record.get("record_stage") == RecordStage.ADMITTED.value
        and record.get("label_status") == LabelStatus.PRIMARY.value
        and record.get("split") == Split.GALLERY.value
        and record.get("label_confidence") == "certain"
    ]


def build_gallery(records: Sequence[dict[str, Any]], sink: ImageSink, encoder: ImageEncoder) -> GalleryBuild:
    build = GalleryBuild(model_id=encoder.model_id)
    selected = sorted(
        gallery_records(records), key=lambda record: (record["landmark_id"], record["image_id"])
    )
    present = [record for record in selected if sink.exists(record["image_id"])]
    build.missing_files = [record["image_id"] for record in selected if not sink.exists(record["image_id"])]
    for start in range(0, len(present), _BATCH):
        batch = present[start : start + _BATCH]
        vectors = encoder.encode([sink.load(record["image_id"]) for record in batch])
        for record, vector in zip(batch, vectors, strict=True):
            build.vectors.append(vector)
            build.image_ids.append(record["image_id"])
            build.landmark_ids.append(record["landmark_id"])
            build.per_landmark[record["landmark_id"]] += 1
    return build
