"""Versioned HTTP API (v1) for the vertical slice: health, version, identify and ask.

Images are validated and decoded in memory and never persisted (NFR-5). Nothing user-supplied is logged.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from eye_of_ra import __version__
from eye_of_ra.adapters.image_store import ImageInputError, PillowDecoder
from eye_of_ra.application.pipeline import PipelineResult, SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.recognition import Identified, RecognitionDecision, Unknown
from eye_of_ra.interfaces.composition import PipelineUnavailableError, make_decoder


class HypothesisOut(BaseModel):
    landmark_id: str
    site_id: str
    score: float
    confidence: float


class DecisionOut(BaseModel):
    status: str
    reason: str | None
    level: str | None
    confidence: float | None
    hypotheses: list[HypothesisOut]


class ImageEvidenceOut(BaseModel):
    image_id: str
    landmark_id: str
    similarity: float
    view_type: str
    source_url: str
    license: str
    attribution_text: str | None
    source_group_id: str | None = None
    rank: int | None = None


class SiteHintOut(BaseModel):
    site_id: str
    candidate_landmark_ids: list[str]
    reason: str


class TextEvidenceOut(BaseModel):
    chunk_id: str
    doc_id: str
    landmark_id: str
    text: str
    source_url: str
    license: str
    attribution_text: str
    lang: str
    score: float
    section: str | None = None
    scope: str | None = None
    support: float | None = None
    related_landmark_ids: list[str] = Field(default_factory=list)


class CitationOut(BaseModel):
    label: str
    evidence_id: str
    sentence_index: int


class AnswerOut(BaseModel):
    text: str
    sentences: list[str]
    citations: list[CitationOut]
    abstained: bool
    abstain_reason: str | None
    lang: str


class VersionsOut(BaseModel):
    api: str
    package: str
    model_id: str
    gallery_size: int
    license_table: str
    recognizer: str | None = None
    rule: str | None = None
    threshold: float | None = None
    min_margin: float | None = None
    dataset_version: str | None = None
    split_version: str | None = None
    manifest_sha256: str | None = None
    calibrated_at: str | None = None
    text_retriever: str | None = None
    fusion_policy: str | None = None


class IdentifyResponse(BaseModel):
    request_id: str
    decision: DecisionOut
    visual_evidence: list[ImageEvidenceOut]
    versions: VersionsOut
    timings_ms: dict[str, float]
    site_hint: SiteHintOut | None = None
    coverage_flags: list[str] = Field(default_factory=list)


class AskResponse(IdentifyResponse):
    text_evidence: list[TextEvidenceOut]
    answer: AnswerOut


def create_app(get_pipeline: Callable[[], SlicePipeline], settings: Settings) -> FastAPI:
    app = FastAPI(title="Blitz: Eye of Ra", version=__version__)
    decoder = make_decoder(settings)

    def pipeline() -> SlicePipeline:
        try:
            return get_pipeline()
        except PipelineUnavailableError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    @app.get("/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/version")
    def version() -> VersionsOut:
        return _versions(pipeline())

    @app.post("/v1/identify", response_model=IdentifyResponse)
    async def identify(image: Annotated[UploadFile, File()]) -> IdentifyResponse:
        started = time.perf_counter()
        decoded = await _read_image(image, decoder, settings)
        active = pipeline()
        result = active.answer(decoded, None)
        return IdentifyResponse(
            request_id=str(uuid.uuid4()),
            decision=_decision(result.decision),
            visual_evidence=[ImageEvidenceOut(**_image_evidence(item)) for item in result.pack.visual],
            versions=_versions(active),
            timings_ms={"total": (time.perf_counter() - started) * 1000},
            site_hint=_site_hint(result),
            coverage_flags=sorted(result.pack.coverage_flags),
        )

    @app.post("/v1/ask", response_model=AskResponse)
    async def ask(
        image: Annotated[UploadFile, File()], question: Annotated[str | None, Form()] = None
    ) -> AskResponse:
        started = time.perf_counter()
        decoded = await _read_image(image, decoder, settings)
        active = pipeline()
        try:
            result = active.answer(decoded, question)
        except DomainError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
        return _ask_response(result, active, (time.perf_counter() - started) * 1000)

    return app


async def _read_image(upload: UploadFile, decoder: PillowDecoder, settings: Settings) -> Any:
    data = await upload.read(settings.max_image_bytes + 1)
    if len(data) > settings.max_image_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail="image too large")
    try:
        decoded, _mime = decoder.decode(data)
    except ImageInputError as exc:
        code = (
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
            if "unsupported" in str(exc)
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(code, detail=str(exc)) from exc
    return decoded


def _versions(active: SlicePipeline) -> VersionsOut:
    meta = active.policy_metadata
    return VersionsOut(
        api="v1",
        package=__version__,
        model_id=active.model_id,
        gallery_size=active.gallery_size,
        license_table=LicenseTable.VERSION,
        recognizer=meta.get("recognizer"),
        rule=meta.get("rule"),
        threshold=meta.get("threshold"),
        min_margin=meta.get("min_margin"),
        dataset_version=meta.get("dataset_dataset_version"),
        split_version=meta.get("dataset_split_version"),
        manifest_sha256=meta.get("dataset_manifest_sha256"),
        calibrated_at=meta.get("calibrated_at"),
        text_retriever=meta.get("text_retriever"),
        fusion_policy=meta.get("fusion_policy"),
    )


def _site_hint(result: PipelineResult) -> SiteHintOut | None:
    hint = result.pack.site_hint
    if hint is None:
        return None
    return SiteHintOut(
        site_id=hint.site_id,
        candidate_landmark_ids=[candidate.landmark_id for candidate in hint.candidates],
        reason=hint.reason.value,
    )


def _decision(decision: RecognitionDecision) -> DecisionOut:
    hypotheses = [
        HypothesisOut(landmark_id=h.landmark_id, site_id=h.site_id, score=h.score, confidence=h.confidence)
        for h in decision.hypotheses
    ]
    if isinstance(decision, Identified):
        return DecisionOut(
            status="identified",
            reason=None,
            level=decision.level.value,
            confidence=decision.confidence,
            hypotheses=hypotheses,
        )
    unknown: Unknown = decision
    return DecisionOut(
        status="unknown", reason=unknown.reason.value, level=None, confidence=None, hypotheses=hypotheses
    )


def _image_evidence(item: Any) -> dict[str, Any]:
    return {
        "image_id": item.image_id,
        "landmark_id": item.landmark_id,
        "similarity": item.similarity,
        "view_type": item.view_type.value,
        "source_url": item.source_url,
        "license": item.license,
        "attribution_text": item.attribution_text,
        "source_group_id": item.source_group_id or None,
        "rank": item.rank,
    }


def _ask_response(result: PipelineResult, active: SlicePipeline, elapsed_ms: float) -> AskResponse:
    answer = result.answer
    return AskResponse(
        request_id=str(uuid.uuid4()),
        decision=_decision(result.decision),
        visual_evidence=[ImageEvidenceOut(**_image_evidence(item)) for item in result.pack.visual],
        text_evidence=[
            TextEvidenceOut(
                chunk_id=item.chunk_id,
                doc_id=item.doc_id,
                landmark_id=item.landmark_id,
                text=item.text,
                source_url=item.source_url,
                license=item.license,
                attribution_text=item.attribution_text,
                lang=item.lang,
                score=item.score,
                section=item.section or None,
                scope=item.scope,
                support=item.support,
                related_landmark_ids=list(item.related_landmark_ids),
            )
            for item in result.pack.text
        ],
        coverage_flags=sorted(result.pack.coverage_flags),
        site_hint=_site_hint(result),
        answer=AnswerOut(
            text=answer.text,
            sentences=list(answer.sentences),
            citations=[
                CitationOut(label=c.label, evidence_id=c.evidence_id, sentence_index=c.sentence_index)
                for c in answer.citations
            ],
            abstained=answer.abstained,
            abstain_reason=answer.abstain_reason,
            lang=answer.lang,
        ),
        versions=_versions(active),
        timings_ms={"total": elapsed_ms},
    )
