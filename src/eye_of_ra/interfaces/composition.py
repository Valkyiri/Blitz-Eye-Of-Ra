"""Composition root: builds adapters from settings and wires them into use cases. The only place adapters are
instantiated for production use."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from eye_of_ra.adapters.corpus import read_aliases, read_conflicts, read_corpus, read_corpus_metadata
from eye_of_ra.adapters.image_store import ImageStore, PillowDecoder
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.adapters.recognizers import make_recognizer
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.retrievers import make_text_retriever
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.build_gallery import gallery_records
from eye_of_ra.application.pipeline import GalleryProvenance, SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.claims import Conflict
from eye_of_ra.domain.corpus import CorpusChunk
from eye_of_ra.domain.ports import Recognizer, TextRetriever
from eye_of_ra.domain.recognition import AbstentionPolicy
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule
from eye_of_ra.domain.slice import SliceSpec
from eye_of_ra.domain.taxonomy import LandmarkRegistry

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


@dataclass(frozen=True, slots=True)
class LoadedPolicy:
    """A calibration file: the Milestone 4 format (two thresholds over nearest-neighbour hits) or format
    version 2 (named recognizer, score rule, thresholds and dataset identifiers)."""

    policy: AbstentionPolicy | RecognitionPolicy
    recognizer_name: str | None
    metadata: dict[str, Any]


def load_policy(path: Path) -> LoadedPolicy:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format_version", 1) >= 2:  # noqa: PLR2004 - calibration format version
        policy = RecognitionPolicy(
            rule=ScoreRule(data["rule"]),
            threshold=float(data["threshold"]),
            min_margin=float(data.get("min_margin", 0.0)),
            score_floor=float(data.get("score_floor", -1.0)),
        )
        metadata = {
            "encoder": data.get("encoder"),
            "frr_target": data.get("frr_target"),
            "calibrated_at": data.get("calibrated_at"),
            **{f"dataset_{key}": value for key, value in dict(data.get("dataset") or {}).items()},
        }
        return LoadedPolicy(policy, str(data["recognizer"]), metadata)
    legacy = AbstentionPolicy(
        min_similarity=float(data["min_similarity"]), min_margin=float(data["min_margin"])
    )
    return LoadedPolicy(legacy, None, {"format_version": 1})


def fitted_recognizer(name: str, index: NumpyGalleryIndex) -> Recognizer:
    recognizer = make_recognizer(name)
    recognizer.fit(index.vectors, index.landmark_ids)
    return recognizer


class PipelineUnavailableError(RuntimeError):
    """Slice artifacts (manifest, gallery index, corpus or calibration) are missing; run the build steps."""


@dataclass(frozen=True, slots=True)
class TextEvidenceStack:
    """Everything the pipeline needs from one corpus directory."""

    chunks: tuple[CorpusChunk, ...]
    retriever: TextRetriever
    aliases: AliasTable
    conflicts: tuple[Conflict, ...]


def load_text_evidence(settings: Settings, corpus_dir: Path, registry: LandmarkRegistry) -> TextEvidenceStack:
    """Validated chunks, the configured retriever variant, the alias table (built aliases or registry only)
    and recorded conflicts. Any corpus defect raises ``CorpusError`` (fail closed)."""
    chunks = read_corpus(corpus_dir)
    aliases = read_aliases(corpus_dir) or AliasTable.from_registry(registry)
    conflicts = tuple(read_conflicts(read_corpus_metadata(corpus_dir)))
    retriever = make_text_retriever(settings.text_retriever, chunks, aliases)
    return TextEvidenceStack(tuple(chunks), retriever, aliases, conflicts)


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
    index = NumpyGalleryIndex.load(paths.gallery_dir)
    loaded = load_policy(paths.calibration)
    encoder_name, image_size = settings.encoder_model, settings.encoder_image_size
    configured = loaded.metadata.get("encoder")
    if configured and configured != f"timm:{encoder_name}@{image_size}":
        raise PipelineUnavailableError(
            f"calibration was fitted with encoder {configured}; settings select "
            f"timm:{encoder_name}@{image_size}"
        )
    text = load_text_evidence(settings, paths.corpus_dir, registry)
    return SlicePipeline(
        registry=registry,
        encoder=TimmEncoder(encoder_name, image_size),
        index=index,
        retriever=text.retriever,
        policy=loaded.policy,
        provenance=provenance_from_records(records),
        recognizer=fitted_recognizer(loaded.recognizer_name, index) if loaded.recognizer_name else None,
        policy_metadata={**loaded.metadata, "text_retriever": settings.text_retriever},
        aliases=text.aliases,
        conflicts=text.conflicts,
        max_question_chars=settings.max_question_chars,
    )


@lru_cache(maxsize=1)
def cached_pipeline(settings: Settings) -> SlicePipeline:
    return build_pipeline(settings)


def make_store(settings: Settings) -> ImageStore:
    return ImageStore(settings.image_store_dir)
