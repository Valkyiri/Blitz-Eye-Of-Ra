"""Composition root: builds adapters from settings and wires them into use cases. The only place adapters are
instantiated for production use."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from eye_of_ra.adapters.bm25 import Bm25Retriever
from eye_of_ra.adapters.corpus import read_corpus
from eye_of_ra.adapters.image_store import ImageStore, PillowDecoder
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.build_gallery import gallery_records
from eye_of_ra.application.pipeline import GalleryProvenance, SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.recognition import AbstentionPolicy
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.slice import SliceSpec

CALIBRATION_FILE = "calibration.json"


@dataclass(frozen=True, slots=True)
class SlicePaths:
    spec: Path
    manifest_dir: Path
    manifest: Path
    review: Path
    corpus_dir: Path
    artifacts_dir: Path
    gallery_dir: Path
    calibration: Path


def slice_paths(settings: Settings, spec: SliceSpec) -> SlicePaths:
    manifest_dir = settings.manifests_dir / spec.slice_id
    artifacts_dir = settings.artifacts_dir / spec.slice_id
    return SlicePaths(
        spec=settings.slice_spec_path,
        manifest_dir=manifest_dir,
        manifest=manifest_dir / "manifest.jsonl",
        review=manifest_dir / "review.json",
        corpus_dir=settings.corpus_dir / spec.slice_id,
        artifacts_dir=artifacts_dir,
        gallery_dir=artifacts_dir / "gallery",
        calibration=artifacts_dir / CALIBRATION_FILE,
    )


def make_decoder(settings: Settings) -> PillowDecoder:
    return PillowDecoder(
        max_bytes=settings.max_image_bytes,
        max_pixels=settings.max_image_pixels,
        allowed_mimes=settings.allowed_mime_types,
    )


def provenance_from_records(records: list[dict[str, Any]]) -> dict[str, GalleryProvenance]:
    return {
        record["image_id"]: GalleryProvenance(
            image_id=record["image_id"],
            landmark_id=record["landmark_id"],
            view_type=ViewType(record.get("view_type") or "unknown"),
            source_url=record["source_url"],
            license=record["license"],
            attribution_text=record.get("attribution_text"),
        )
        for record in gallery_records(records)
    }


def load_policy(path: Path) -> AbstentionPolicy:
    data = json.loads(path.read_text(encoding="utf-8"))
    return AbstentionPolicy(
        min_similarity=float(data["min_similarity"]), min_margin=float(data["min_margin"])
    )


class PipelineUnavailableError(RuntimeError):
    """Slice artifacts (manifest, gallery index, corpus or calibration) are missing; run the build steps."""


def build_pipeline(settings: Settings) -> SlicePipeline:
    from eye_of_ra.adapters.timm_encoder import TimmEncoder  # noqa: PLC0415 - torch import deferred to first use

    spec = load_slice_spec(settings.slice_spec_path)
    paths = slice_paths(settings, spec)
    missing = [
        str(p)
        for p in (paths.manifest, paths.gallery_dir, paths.corpus_dir, paths.calibration)
        if not p.exists()
    ]
    if missing:
        raise PipelineUnavailableError("missing slice artifacts: " + ", ".join(missing))
    registry = load_registry(settings.registry_path)
    records = read_manifest_records(paths.manifest)
    return SlicePipeline(
        registry=registry,
        encoder=TimmEncoder(settings.encoder_model, settings.encoder_image_size),
        index=NumpyGalleryIndex.load(paths.gallery_dir),
        retriever=Bm25Retriever(read_corpus(paths.corpus_dir)),
        policy=load_policy(paths.calibration),
        provenance=provenance_from_records(records),
    )


@lru_cache(maxsize=1)
def cached_pipeline(settings: Settings) -> SlicePipeline:
    return build_pipeline(settings)


def make_store(settings: Settings) -> ImageStore:
    return ImageStore(settings.image_store_dir)
