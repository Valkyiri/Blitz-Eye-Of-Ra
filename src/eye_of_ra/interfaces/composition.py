"""Composition root: builds adapters from settings and wires them into use cases. The only place adapters are
instantiated for production use."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from eye_of_ra.adapters.corpus import (
    CorpusError,
    documents_by_id,
    read_aliases,
    read_conflicts,
    read_corpus,
    read_corpus_metadata,
)
from eye_of_ra.adapters.image_store import (
    UPLOAD_METADATA_LIMIT,
    UPLOAD_PARSER_STEPS,
    ImageStore,
    PillowDecoder,
)
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.adapters.portal_store import PortalStoreError, SqlitePortalStore
from eye_of_ra.adapters.question_lexicon import read_question_lexicon
from eye_of_ra.adapters.recognizers import make_recognizer
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.retrievers import make_text_retriever
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.build_gallery import gallery_records
from eye_of_ra.application.pipeline import DEFAULT_VISUAL_K, SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answer_generation import AnswerConfig, own_listing_chunks
from eye_of_ra.domain.answers import AnswerPolicy
from eye_of_ra.domain.catalogue import CatalogueSource
from eye_of_ra.domain.claims import Conflict
from eye_of_ra.domain.corpus import CorpusChunk, SourceKind
from eye_of_ra.domain.deployment import DeploymentFacts, Environment, deployment_problems
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.images import SUPPORTED_IMAGE_TYPES
from eye_of_ra.domain.licensing import PUBLIC_DOMAIN_LICENSES, LicenseTable
from eye_of_ra.domain.ports import Recognizer, TextRetriever
from eye_of_ra.domain.question_language import QuestionLexicon
from eye_of_ra.domain.recognition import AbstentionPolicy
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule
from eye_of_ra.domain.slice import SliceSpec
from eye_of_ra.domain.source_statements import SourceInfo
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.urls import normalize_url
from eye_of_ra.domain.visual_evidence import FusionPolicy, GalleryProvenance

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
    """The decoder of collection and evaluation: nothing is resized."""
    return PillowDecoder(
        max_bytes=settings.max_image_bytes,
        max_pixels=settings.max_image_pixels,
        allowed_mimes=settings.allowed_mime_types,
    )


def verify_encoder(model_id: str, loaded_sha256: str, gallery_dir: Path) -> None:
    """The encoder must be the one the gallery was built with (``gallery_build.json``; NFR-6, Milestone 11):
    the same model identifier, input size included, and weights whose SHA-256 is the one recorded. Another
    encoder would embed photographs differently from the gallery, the calibration and every reported number.
    Fail closed: no record, no service."""
    record_path = gallery_dir / "gallery_build.json"
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        recorded = record["weights"]["sha256"]
        recorded_model = record["model_id"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PipelineUnavailableError(
            f"no checksum of the encoder weights is recorded in {record_path}"
        ) from exc
    if model_id != recorded_model:
        raise PipelineUnavailableError(
            f"the gallery was built with encoder {recorded_model}; the service would use {model_id}"
        )
    if loaded_sha256 != recorded:
        raise PipelineUnavailableError(
            "the encoder weights do not match the checksum recorded when the gallery was built "
            f"(loaded {loaded_sha256[:12]}, recorded {str(recorded)[:12]})"
        )


class UnsupportedConfigurationError(RuntimeError):
    """The settings ask for something this service does not do."""


def check_settings(settings: Settings) -> None:
    """What ``Settings`` cannot check without importing the domain: every configured image type is one the
    decoder reads (the registry ``domain.images.SUPPORTED_IMAGE_TYPES``), and the rules of the deployment
    profile (``domain/deployment.py``: staging and production never run the development identity). Run by
    every command before it does anything, and by ``create_app``; it repeats the refusal of stored uploads for
    settings built without validation."""
    if settings.persist_user_images:
        raise UnsupportedConfigurationError(
            "persist_user_images: storing uploads is not implemented; uploads are never stored"
        )
    unknown = set(settings.allowed_mime_types) - SUPPORTED_IMAGE_TYPES
    if not settings.allowed_mime_types or unknown:
        raise UnsupportedConfigurationError(
            f"allowed_mime_types: must be a non-empty list of types from {sorted(SUPPORTED_IMAGE_TYPES)}"
        )
    problems = deployment_problems(deployment_facts(settings))
    if problems:
        # every rule the profile breaks at once, without a value (tourism product T7, D-046): fail closed
        raise UnsupportedConfigurationError("; ".join(problems))


def deployment_facts(settings: Settings, environ: Mapping[str, str] | None = None) -> DeploymentFacts:
    """What the deployment rules look at (``domain/deployment.py``): the settings, and whether the process
    may fetch a model (``HF_HUB_OFFLINE``, read from the environment, not a setting of this service)."""
    variables = os.environ if environ is None else environ
    return DeploymentFacts(
        environment=Environment(settings.environment),
        portal_identity=settings.portal_identity,
        dev_secret_set=settings.portal_dev_secret is not None,
        public_host=settings.public_host,
        log_level=settings.log_level,
        strip_exif=settings.strip_exif,
        # exactly "1": the Hugging Face library reads " 1" as online (T7 review F2)
        models_offline=variables.get("HF_HUB_OFFLINE") == "1",
    )


def make_upload_decoder(settings: Settings) -> PillowDecoder:
    """The decoder of uploaded photographs (API and ``ask``): reduced to ``max_decoded_side``; a PNG whose
    text and colour profiles exceed ``UPLOAD_METADATA_LIMIT``, and a PNG or JPEG whose header takes more than
    ``UPLOAD_PARSER_STEPS`` steps to parse, refused."""
    return PillowDecoder(
        max_bytes=settings.max_image_bytes,
        max_pixels=settings.max_image_pixels,
        allowed_mimes=settings.allowed_mime_types,
        max_side=settings.max_decoded_side,
        max_metadata=UPLOAD_METADATA_LIMIT,
        max_steps=UPLOAD_PARSER_STEPS,
    )


@dataclass(frozen=True, slots=True)
class ProvenanceLoad:
    """Validated gallery provenance plus the gallery images excluded with the reason (fail closed per
    record: an invalid URL, an inadmissible license or missing attribution keeps an image out of evidence)."""

    valid: dict[str, GalleryProvenance]
    excluded: dict[str, str]


def load_provenance(
    records: list[dict[str, Any]], license_table: LicenseTable | None = None
) -> ProvenanceLoad:
    table = license_table or LicenseTable()
    valid: dict[str, GalleryProvenance] = {}
    excluded: dict[str, str] = {}
    for record in gallery_records(records):
        image_id = str(record["image_id"])
        problem = _provenance_problem(record, table)
        if problem is not None:
            excluded[image_id] = problem
            continue
        valid[image_id] = GalleryProvenance(
            image_id=image_id,
            landmark_id=str(record["landmark_id"]),
            view_type=ViewType(record.get("view_type") or "unknown"),
            source_url=str(record["source_url"]),
            license=str(record["license"]),
            attribution_text=record.get("attribution_text"),
            source_group_id=str(record.get("source_group_id") or ""),
            phash=record.get("phash") or None,
        )
    return ProvenanceLoad(valid, excluded)


def _provenance_problem(record: dict[str, Any], table: LicenseTable) -> str | None:
    for key in ("landmark_id", "source_url", "license"):
        if not isinstance(record.get(key), str) or not str(record.get(key)).strip():
            return f"missing {key}"
    try:
        url = normalize_url(str(record["source_url"]))
    except ValueError:
        return "invalid source_url"
    if not url.startswith(("https://", "http://")):
        return "source_url is not http(s)"
    if not table.classify(str(record["license"])).admissible:
        return f"license {record['license']!r} not admissible"
    if record["license"] not in PUBLIC_DOMAIN_LICENSES and not record.get("attribution_text"):
        return "missing attribution"
    try:
        ViewType(record.get("view_type") or "unknown")
    except ValueError:
        return f"unknown view_type {record.get('view_type')!r}"
    return None


def provenance_from_records(records: list[dict[str, Any]]) -> dict[str, GalleryProvenance]:
    """Validated provenance only (see ``load_provenance`` for the excluded records)."""
    return load_provenance(records).valid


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
    sources: dict[str, SourceInfo]
    documents: tuple[CatalogueSource, ...] = ()


def load_text_evidence(settings: Settings, corpus_dir: Path, registry: LandmarkRegistry) -> TextEvidenceStack:
    """Validated chunks, the configured retriever variant, the alias table (built aliases or registry only)
    and recorded conflicts. Any corpus defect raises ``CorpusError`` (fail closed)."""
    chunks = read_corpus(corpus_dir)
    aliases = read_aliases(corpus_dir) or AliasTable.from_registry(registry)
    metadata = read_corpus_metadata(corpus_dir)
    conflicts = tuple(read_conflicts(metadata))
    retriever = make_text_retriever(settings.text_retriever, chunks, aliases)
    return TextEvidenceStack(
        tuple(chunks), retriever, aliases, conflicts, source_records(metadata), catalogue_sources(metadata)
    )


def usable_text_evidence(
    settings: Settings, corpus_dir: Path, registry: LandmarkRegistry
) -> TextEvidenceStack:
    """``load_text_evidence`` for serving: a missing, corrupt or inconsistent corpus makes the pipeline
    unavailable (HTTP 503 with the reason) instead of surfacing as an internal error. No answer is produced
    without a corpus that passed validation."""
    try:
        return load_text_evidence(settings, corpus_dir, registry)
    except CorpusError as exc:
        raise PipelineUnavailableError(f"text corpus unusable: {exc}") from exc


def structured_chunks(chunks: tuple[CorpusChunk, ...]) -> dict[str, tuple[CorpusChunk, ...]]:
    """Per landmark, the chunks of structured statements (Wikidata): coordinates, location, inception and
    dimensions as one statement per sentence, which the pipeline consults for core-fact questions."""
    found: dict[str, list[CorpusChunk]] = {}
    for chunk in chunks:
        if chunk.kind == SourceKind.WIKIDATA.value:
            found.setdefault(chunk.landmark_id, []).append(chunk)
    return {landmark_id: tuple(items) for landmark_id, items in found.items()}


def conflicting_chunks(
    chunks: tuple[CorpusChunk, ...], conflicts: tuple[Conflict, ...]
) -> dict[str, CorpusChunk]:
    """The chunks that take part in a conflict recorded at corpus build (a measure or a building date on
    which two sources disagree), by id: when one of them is evidence for a question, the other is added."""
    involved = {chunk_id for conflict in conflicts for chunk_id in conflict.chunk_ids}
    return {chunk.chunk_id: chunk for chunk in chunks if chunk.chunk_id in involved}


def source_records(metadata: Mapping[str, Any]) -> dict[str, SourceInfo]:
    """The source catalogue of the corpus: attribution records (publisher, title, revision, retrieval time)
    of its documents. A document without a title or publisher is left out of the catalogue, and the grounded
    answer policy does not quote a passage whose document is not in it."""
    records: dict[str, SourceInfo] = {}
    for doc_id, document in documents_by_id(metadata).items():
        title, publisher = str(document.get("title") or ""), str(document.get("publisher") or "")
        if not title or not publisher:
            continue
        revision = document.get("revision_id")
        records[doc_id] = SourceInfo(
            doc_id=doc_id,
            title=title,
            publisher=publisher,
            kind=str(document.get("kind") or ""),
            revision_id=revision if isinstance(revision, int) else None,
            retrieved_at=str(document.get("retrieved_at") or ""),
        )
    return records


def catalogue_sources(metadata: Mapping[str, Any]) -> tuple[CatalogueSource, ...]:
    """The documents of the corpus as the landmark catalogue lists them: only those of the source
    catalogue (a title and a publisher, see ``source_records``) that name their landmark, their license
    and their scope and have an http(s) address. A document that lacks any of these is left out, and
    a local path never enters the catalogue."""
    listed: list[CatalogueSource] = []
    quotable = source_records(metadata)
    for doc_id, document in documents_by_id(metadata).items():
        url, landmark_id = str(document.get("url") or ""), str(document.get("landmark_id") or "")
        license_id, scope = str(document.get("license") or ""), str(document.get("scope") or "")
        if doc_id not in quotable or not (landmark_id and license_id and scope):
            continue
        if not url.startswith(("https://", "http://")):
            continue
        info = quotable[doc_id]
        listed.append(
            CatalogueSource(
                doc_id=doc_id,
                landmark_id=landmark_id,
                title=info.title,
                publisher=info.publisher,
                kind=info.kind,
                url=url,
                license=license_id,
                scope=scope,
                retrieved_at=info.retrieved_date,
            )
        )
    return tuple(listed)


def build_pipeline(
    settings: Settings,
    fusion_policy: FusionPolicy | None = None,
    answer_policy: AnswerPolicy | None = None,
    text_k: int | None = None,
    widen_evidence: bool | None = None,
    visual_k: int | None = None,
) -> SlicePipeline:
    """The production pipeline; ``fusion_policy``, ``answer_policy``, ``text_k``, ``widen_evidence`` and
    ``visual_k`` override the configured values (evaluation of variants). ``visual_k=0`` returns no
    supporting photographs: with the baseline fusion policy that is recognition plus text-only retrieval,
    the comparison system of AC-14."""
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
    text = usable_text_evidence(settings, paths.corpus_dir, registry)
    provenance = load_provenance(records)
    if fusion_policy is None:
        try:
            fusion_policy = FusionPolicy(settings.fusion_policy)
        except ValueError as exc:
            raise PipelineUnavailableError(f"unknown fusion policy {settings.fusion_policy!r}") from exc
    if answer_policy is None:
        try:
            answer_policy = AnswerPolicy(settings.answer_policy)
        except ValueError as exc:
            raise PipelineUnavailableError(f"unknown answer policy {settings.answer_policy!r}") from exc
    encoder = TimmEncoder(encoder_name, image_size, revision=settings.encoder_revision)
    verify_encoder(encoder.model_id, encoder.asset().sha256, paths.gallery_dir)
    pipeline = SlicePipeline(
        registry=registry,
        encoder=encoder,
        index=index,
        retriever=text.retriever,
        policy=loaded.policy,
        provenance=provenance.valid,
        recognizer=fitted_recognizer(loaded.recognizer_name, index) if loaded.recognizer_name else None,
        policy_metadata={
            **loaded.metadata,
            "text_retriever": settings.text_retriever,
            "excluded_gallery_images": len(provenance.excluded),
        },
        aliases=text.aliases,
        conflicts=text.conflicts,
        max_question_chars=settings.max_question_chars,
        fusion_policy=fusion_policy,
        excluded_gallery=provenance.excluded,
        max_per_group=settings.visual_max_per_group,
        text_k=text_k or settings.text_evidence_k,
        visual_k=DEFAULT_VISUAL_K if visual_k is None else visual_k,
        answer_policy=answer_policy,
        sources=text.sources,
        answer_config=AnswerConfig(
            max_claims=settings.max_answer_claims,
            visitor_info_max_age_days=settings.visitor_info_max_age_days,
        ),
        listing_chunks=own_listing_chunks(text.chunks, text.aliases),
        fact_chunks=structured_chunks(text.chunks),
        conflict_chunks=conflicting_chunks(text.chunks, text.conflicts),
        source_documents=text.documents,
        widen_evidence=settings.answer_intent_evidence if widen_evidence is None else widen_evidence,
    )
    try:
        pipeline.catalogue  # noqa: B018 - built now so that a gallery the registry cannot describe stops here
    except DomainError as exc:
        raise PipelineUnavailableError(f"gallery and registry disagree: {exc}") from exc
    return pipeline


@lru_cache(maxsize=1)
def cached_pipeline(settings: Settings) -> SlicePipeline:
    return build_pipeline(settings)


def load_question_lexicon(settings: Settings) -> QuestionLexicon:
    """The phrasings of questions in French, Spanish and Arabic (tourism product T2); read fail-closed."""
    return read_question_lexicon(settings.question_lexicon_path)


def make_store(settings: Settings) -> ImageStore:
    return ImageStore(settings.image_store_dir)


PORTAL_UNAVAILABLE_ERRORS: Final = (PortalStoreError, sqlite3.Error)
"""What makes the partner portal unavailable (503): its store missing, of another schema, or failing."""


def portal_secret(settings: Settings) -> bytes | None:
    """The development tokens' secret when the portal is on (``portal_identity=fake``); ``None`` when off."""
    if settings.portal_identity != "fake" or settings.portal_dev_secret is None:
        return None
    return settings.portal_dev_secret.get_secret_value().encode("utf-8")


def make_portal_store(settings: Settings) -> SqlitePortalStore:
    """The portal's store, checked before use (fails closed with ``PortalStoreError``). Never created here:
    ``eye-of-ra portal-init`` creates it."""
    if settings.portal_store_path is None:
        raise PortalStoreError("portal_store_path is not set")
    store = SqlitePortalStore(settings.portal_store_path)
    store.check()
    return store
