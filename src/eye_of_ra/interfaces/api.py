"""Versioned HTTP API (v1): health, version, limits, the landmark catalogue, identify, ask and evidence
thumbnails, plus the demonstration page that calls them (``web_ui``).

Images are validated and decoded in memory and never persisted (NFR-5). Nothing user-supplied is logged. The
response models of this module are the contract: the OpenAPI document is generated from them
(``eye-of-ra openapi``) and a test compares the committed copy with the running application.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable, Collection
from functools import lru_cache
from typing import Annotated, Any, Final

from fastapi import FastAPI, File, Form, Path, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartParser

from eye_of_ra import __version__
from eye_of_ra.adapters.image_store import (
    WEBP_PIXEL_SHARE,
    ImageInputError,
    ImageProblem,
    PillowDecoder,
)
from eye_of_ra.adapters.qr_codes import qr_code
from eye_of_ra.application.guest import GuestService
from eye_of_ra.application.multilingual import answer_interpreted, interpreter_for
from eye_of_ra.application.pipeline import PipelineResult, SlicePipeline
from eye_of_ra.application.portal import PortalService
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.catalogue import CatalogueEntry, find_entry
from eye_of_ra.domain.deployment import HSTS_VALUE, STRICT_ENVIRONMENTS, Environment
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.grounding import ClaimVerdict
from eye_of_ra.domain.guest_guides import DEFAULT_ORIGIN
from eye_of_ra.domain.images import DecodedImage
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.locales import Locale
from eye_of_ra.domain.locations import LandmarkLocation
from eye_of_ra.domain.portal_ports import PortalStore
from eye_of_ra.domain.queries import sanitize_question
from eye_of_ra.domain.question_language import QuestionInterpretation, QuestionInterpreter, QuestionLexicon
from eye_of_ra.domain.recognition import Identified, RecognitionDecision, Unknown
from eye_of_ra.interfaces.admission import RETRY_AFTER_SECONDS, AdmissionMiddleware, Lease, UploadAdmission
from eye_of_ra.interfaces.api_errors import (
    ASK_ERROR_RESPONSES,
    DUPLICATE_PARTS_DETAIL,
    EVIDENCE_IMAGE_NOT_FOUND,
    GENERAL_ERROR_RESPONSES,
    IDENTIFY_ERROR_RESPONSES,
    IMAGE_TOO_LARGE,
    IMAGE_TOO_MANY_PIXELS,
    INVALID_IMAGE,
    INVALID_QUESTION,
    INVALID_REQUEST,
    LANDMARK_NOT_FOUND,
    LOCALE_DETAIL,
    MULTIPART_OVERHEAD_BYTES,
    NOT_FOUND,
    NOT_READY,
    NOT_READY_DETAIL,
    PIPELINE_ERROR_RESPONSES,
    PIPELINE_UNAVAILABLE,
    PIPELINE_UNAVAILABLE_DETAIL,
    PORTAL_UNAVAILABLE,
    PORTAL_UNAVAILABLE_DETAIL,
    UNSUPPORTED_IMAGE_TYPE,
    UNSUPPORTED_PIXEL_FORMAT,
    ApiError,
    BodyLimitMiddleware,
    ErrorResponse,
    FieldErrorOut,
    HostGuardMiddleware,
    RequestContextMiddleware,
    UnhandledErrorMiddleware,
    host_name,
    install_error_handlers,
    request_id_of,
)
from eye_of_ra.interfaces.composition import (
    PORTAL_UNAVAILABLE_ERRORS,
    PipelineUnavailableError,
    UnsupportedConfigurationError,
    check_settings,
    load_question_lexicon,
    make_portal_store,
    make_store,
    make_upload_decoder,
    portal_secret,
)
from eye_of_ra.interfaces.guest_api import (
    GUEST_PREFIX,
    GuestBodyDeadlineMiddleware,
    GuestLimiter,
    install_guest,
)
from eye_of_ra.interfaces.guest_api import MAX_BODY_BYTES as GUEST_MAX_BODY_BYTES
from eye_of_ra.interfaces.metrics import ServiceMetrics
from eye_of_ra.interfaces.portal_api import MAX_BODY_BYTES as PORTAL_MAX_BODY_BYTES
from eye_of_ra.interfaces.portal_api import (
    PORTAL_PREFIX,
    PortalGate,
    PortalGateMiddleware,
    PortalLimiter,
    install_portal,
)
from eye_of_ra.interfaces.service_logging import redact_paths
from eye_of_ra.interfaces.web_ui import install_ui

logger = logging.getLogger("eye_of_ra.api")

API_CONTRACT_VERSION: Final = "1.6.0"
"""Version of the v1 contract as an OpenAPI document. An addition raises the minor number; a removal or a
change of meaning needs ``/v2``."""
OPENAPI_PATH: Final = "/v1/openapi.json"
THUMBNAIL_PATH: Final = "/v1/evidence/images/{image_id}"
THUMBNAIL_MAX_SIDE: Final = 360
THUMBNAIL_CACHE_SIZE: Final = 256
QUESTION_SCAN_FACTOR: Final = 16
"""A question longer than this many times the limit is refused without being normalised first."""
RESEARCH_NOTICE: Final = (
    "This is a research demonstration. Recognition is limited to supported landmarks, and unknown-landmark "
    "detection remains under validation."
)
_BYTES_PER_MB: Final = 1024 * 1024
_BYTES_PER_KB: Final = 1024
_PIXELS_PER_MP: Final = 1_000_000
_DESCRIPTION: Final = f"""{RESEARCH_NOTICE}

**What it does.** `POST /v1/identify` takes a photograph and returns a decision: one of the supported
landmarks (`GET /v1/landmarks`) or `unknown`. `POST /v1/ask` returns the same decision with a grounded
answer whose sentences cite the evidence returned with it. An answer is made of statements quoted from the
listed sources and checked by rules; no statement is human-verified, and a rule check does not establish
that a statement is true.

**Uploads.** One image per request as multipart field `image`. The accepted types, the size limits and the
question length are served by `GET /v1/limits`; a WebP image may have at most half of `max_image_pixels`,
because decoding it needs about three times the memory. The type is decided from the image bytes: the file
name and the declared content type are ignored. Images are decoded in memory and are not stored. An image
larger than the service's processing size (3072 pixels on the longer side by default) is reduced before
recognition so that its longer side is at most that size (a JPEG to between half and all of it); a smaller
one is used as it is; the model itself sees the central 224 x 224 pixels after the shorter side is resized
to 224. A PNG whose text and colour profiles could expand to more than 8 MiB, a PNG or JPEG with more than
65,536 metadata chunks or segments, and a 16-bit greyscale image (`unsupported_pixel_format`) are refused.

**Load.** At most `max_concurrent_processing` photographs are decoded or recognised at a time and at most
`max_waiting_uploads` more wait their turn (`GET /v1/limits`). An upload beyond that is answered at once,
before its body is read, with 503 `overloaded` and `Retry-After`; so is an upload that waited too long for its
turn. The body of an upload must arrive within the time allowed (408 `request_timeout`), and processing must
end within it (503 `processing_timeout`, with `Retry-After`).

**Scores.** `score` is the recognizer's identity score and `confidence` is where the decision score lies
between the acceptance threshold (0) and the top of the scale (1). Neither is a probability.

**Errors.** Every error is an `ErrorResponse` with a stable `code`, a `detail` for a person and the
`request_id` that is also sent as `X-Request-ID`. A `detail` is a fixed sentence: it never contains a path,
a trace or what the client sent. Besides the responses listed with each operation, any address can answer
404 `not_found`, 405 `method_not_allowed` (with `Allow`) and 413 `request_too_large` (a declared
`Content-Length` above `max_request_bytes`, whatever the method; an operation that reads its body refuses
as soon as the bytes read pass that limit). Under `eye-of-ra serve`, a `Host` header that does not name this
machine is answered 400 `invalid_host`, and an upload or a change a browser marks as coming from another
site or another origin of this machine 403 `cross_site_request`.

**Partner portal** (`/v1/portal/...`, contract 1.4.0, tourism product T5). Development only: organisations,
members, roles, curated itineraries, branded links (drafts) and an audit log, for synthetic organisations
signed in with a development token (`Authorization: Bearer ...`, issued by `eye-of-ra portal-dev-token`; no
route issues one). Off by default: every portal address then answers 404 `not_found`. Access comes only from
a membership; a missing, foreign or malformed identifier is the same 404 as an unknown address. It is not
production authentication, and the tourist routes above need no account.

**Guest guides** (`/v1/guest/...` and the portal's guides, QR codes and figures, contract 1.5.0, tourism
product T6). Development only, on this machine, and only while the portal is on: an organisation's
administrator approves a branded link's guide for the local preview (nothing is published to the public);
any later edit takes it out of the preview until it is approved again. A guest opens a guide by its random
code, without an account; counting is sent only with the guest's agreement, kept as one number per day,
event, place and origin, never shown below 10, and deleted after the retention period. Every figure is
synthetic or from the local preview: none describes tourists.

**Readiness** (`/v1/ready`, contract 1.6.0, tourism product T7). For the operator on this machine only:
whether the recognition pipeline and the partner portal's store can be used, without a reason (the log has
it). In the staging and production profiles, a request addressed to the public host name through the TLS
proxy never reaches `/v1/ready` or `/v1/metrics`, although the proxy runs on this machine.
"""
_TAGS: Final = [
    {"name": "service", "description": "Liveness, versions and limits."},
    {"name": "catalogue", "description": "The landmarks this service can recognise."},
    {"name": "recognition", "description": "Identification and grounded answers for an uploaded photograph."},
    {"name": "evidence", "description": "Reduced copies of the reference photographs shown as evidence."},
    {
        "name": "portal",
        "description": "Partner portal (tourism product T5): development identity and synthetic data only.",
    },
    {
        "name": "guest",
        "description": "Guest guides on the local preview (tourism product T6): no account; counting only "
        "with the guest's agreement.",
    },
]


class HealthOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    """Whether this service can answer, for the operator on this machine (added in contract 1.6.0, tourism
    product T7). It says which part is unavailable, never why: the service's log says why."""

    status: str = Field(description="Always `ready`: otherwise the answer is 503 `not_ready`.")
    environment: str = Field(
        description="The deployment profile: `development`, `test`, `staging` or `production`."
    )
    pipeline: str = Field(description="`ok` or `unavailable`: the model, the gallery and the corpus.")
    portal: str = Field(description="`off`, `ok` or `unavailable` (the partner portal's store).")
    guest_guides: str = Field(description="`on` or `off`: guides are served only while the portal is on.")


class StageDurationsOut(BaseModel):
    count: int
    sum_seconds: float
    max_seconds: float
    buckets: dict[str, int] = Field(
        description="Successful computations by duration: `le_<seconds>` up to that bound, `above` beyond "
        "the last."
    )


class MetricsOut(BaseModel):
    """Counters of this service since it started. Every key is a value of the service (a declared route, a
    status, an error code, a stage and its outcome), never anything a client sent. Added in contract 1.1.0."""

    uptime_seconds: float
    requests: dict[str, dict[str, int]] = Field(
        description="Requests by declared route (`-`: a path the service does not declare) and HTTP "
        "status (`0`: no response was sent, the client having left or the server stopping). A request "
        "refused before routing (overload, body limit, host) counts under the route its path names."
    )
    errors: dict[str, int] = Field(description="Error responses by code.")
    processing: dict[str, dict[str, int]] = Field(
        description="Computations by stage (`decode`, `recognise`) and outcome: `succeeded`, "
        "`refused:<kind>` (the image was refused), `failed`, `cancelled`, `processing_timeout`."
    )
    durations: dict[str, StageDurationsOut] = Field(
        description="Durations of successful computations by stage."
    )
    load: dict[str, int] = Field(
        description="Now: `admitted` uploads inside the service, `processing` slots taken (a slot stays "
        "taken while the thread of an ended request runs), and the bounds `capacity` and "
        "`processing_limit`."
    )


class LimitsOut(BaseModel):
    """What a request must respect. The image type is decided from the bytes of the upload."""

    max_image_bytes: int
    max_image_pixels: int
    max_request_bytes: int
    allowed_image_types: list[str]
    max_question_chars: int
    images_persisted: bool = Field(
        description="Whether uploaded photographs are kept after the response. Always false: this service "
        "has no code that stores an upload."
    )
    max_webp_image_pixels: int = Field(
        description="The pixel limit of a WebP image: half of `max_image_pixels` (decoding WebP needs about "
        "three times the memory). Added in contract 1.1.0."
    )
    max_processing_side: int = Field(
        description="A photograph whose longer side exceeds this is reduced before recognition. "
        "Added in 1.1.0."
    )
    model_input_side: int = Field(
        description="The model sees a centre crop of this many pixels square, after the shorter side of the "
        "photograph is resized to it. Added in 1.1.0."
    )
    max_concurrent_processing: int = Field(
        description="How many photographs are decoded or recognised at a time. Added in 1.1.0."
    )
    max_waiting_uploads: int = Field(
        description="How many more uploads may wait their turn; beyond that an upload is answered 503 "
        "`overloaded` with `Retry-After`. Added in 1.1.0."
    )
    retry_after_seconds: int = Field(
        description="The `Retry-After` sent with `overloaded` and `processing_timeout`. Added in 1.1.0."
    )


class PlaceOut(BaseModel):
    id: str
    name_en: str
    name_ar: str


class SourceOut(BaseModel):
    """A text source that can be quoted about a landmark, as pinned in the corpus."""

    doc_id: str
    title: str
    publisher: str
    kind: str
    url: str
    license: str
    scope: str = Field(description="`landmark`, `site` or `mention`: what the document is about.")
    retrieved_at: str | None = None


class LocationOut(BaseModel):
    """Where one cited source places a landmark (added in contract 1.3.0, tourism product T4). The values
    are those of the source's statement as the corpus writes it (five decimal places, whatever the source's
    precision, which is not recorded), so a client shows them as approximate. Not a route, a distance or a
    map."""

    latitude: float
    longitude: float
    scope: str = Field(
        description="`landmark` when the cited item is the monument itself, `site` when it is the site that "
        "holds it: the position is then the site's, not the monument's."
    )
    item: str = Field(description="The cited item (a Wikidata Q-identifier).")
    format_decimals: int = Field(
        description="Decimal places the corpus builder writes for every coordinate: a format, not a "
        "precision."
    )
    source_precision: float | None = Field(
        default=None,
        description="The precision the source states for the values, in degrees; `null` when the corpus "
        "does not record it (every location of contract 1.3.0), so the values are approximate.",
    )
    source_document: str = Field(
        description="The corpus document the statement is quoted from, with the source's revision."
    )
    source_title: str
    source_publisher: str
    source_url: str = Field(description="The source at the revision the corpus quotes.")
    source_license: str
    retrieved_at: str | None = Field(default=None, description="When the corpus retrieved the source.")
    independent_sources: int = Field(
        description="Independent sources that agree within 100 m. One means not cross-checked."
    )
    validation: str = Field(
        description="`single_source` (not cross-checked against a second source) or `cross_checked`."
    )


class LandmarkOut(BaseModel):
    """A landmark this service can recognise: it has reference photographs in the gallery."""

    id: str
    name_en: str
    name_ar: str
    aliases_en: list[str]
    kind: str
    era: str
    site: PlaceOut
    region: PlaceOut
    reference_images: int = Field(description="Reference photographs of this landmark in the gallery index.")
    text_sources: int = Field(description="Documents of the text corpus that can be quoted about it.")
    validation_status: str = Field(
        description="The registry's status of the identity; `unvalidated` until its labels are audited."
    )
    location: LocationOut | None = Field(
        default=None,
        description="Where one cited source places it; `null` when no cited source does. Added in 1.3.0.",
    )


class LandmarkDetailOut(LandmarkOut):
    sources: list[SourceOut]


class LandmarkListResponse(BaseModel):
    dataset_version: str | None
    count: int
    landmarks: list[LandmarkOut]


class HypothesisOut(BaseModel):
    landmark_id: str
    site_id: str
    score: float = Field(
        description="Identity score of the recognizer (cosine similarity to the closest reference "
        "photograph for the nearest-neighbour recognizer). Not a probability."
    )
    confidence: float = Field(
        description="Where the decision score lies between the acceptance threshold (0) and the top of the "
        "scale (1). A rescaling of the score, not a calibrated probability."
    )


class DecisionOut(BaseModel):
    status: str = Field(description="`identified` or `unknown`.")
    reason: str | None = Field(
        description="Why the image was not identified: `low_similarity`, `low_margin`, `no_gallery` or "
        "`input_rejected`. Null when identified."
    )
    level: str | None = Field(description="`monument` or `site` for an identification, else null.")
    confidence: float | None = Field(
        description="Rescaled decision score in [0, 1] for an identification, else null. Not a probability."
    )
    hypotheses: list[HypothesisOut] = Field(
        description="Candidates in descending score order. For an `unknown` decision they are diagnostics, "
        "not an identification."
    )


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
    thumbnail_url: str | None = Field(
        default=None,
        description="Path of a reduced copy of the photograph on this service, or null when none is served. "
        "Show it only together with the attribution, the license and the source link.",
    )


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


class ClaimVerificationOut(BaseModel):
    """What the rule-based verifier found for one claim: one result per question (``passed``, ``failed`` or
    ``not_applicable``), the level of factual support and the reason in words. These are rule checks on the
    retrieved evidence; none of them establishes that a statement is true."""

    citation_validity: str
    verbatim_integrity: str
    entity_scope: str
    question_relevance: str
    temporal_support: str
    factual_support: str
    outcome: str
    reason: str


class ClaimOut(BaseModel):
    """One answer sentence as a typed claim (Milestone 8): its kind, the evidence it cites and, for a
    statement quoted from a text source, the quoted words and the date the source gives for them."""

    sentence_index: int
    kind: str
    subject_landmark_id: str
    labels: list[str]
    evidence_ids: list[str]
    quote: str | None = None
    listing: str | None = None
    time_sensitive: bool = False
    as_of: str | None = None
    disputed: bool = False
    scope: str | None = None
    source_doc_ids: list[str] = Field(default_factory=list)
    source_class: str | None = None
    corroborated_by: list[str] = Field(default_factory=list)
    contradicted_by: list[str] = Field(default_factory=list)
    verification: ClaimVerificationOut | None = None


class NoticeOut(BaseModel):
    code: str
    text: str


class VerificationIssueOut(BaseModel):
    code: str
    message: str
    location: str | None = None


class AnswerOut(BaseModel):
    text: str
    """The cited sentences joined (unchanged since Milestone 4): every sentence carries a citation."""
    text_with_notices: str = ""
    """The sentences with the notices in reading order, for display (added in Milestone 8)."""
    sentences: list[str]
    citations: list[CitationOut]
    abstained: bool
    abstain_reason: str | None
    lang: str
    status: str = "answered"
    question_intent: str | None = None
    claims: list[ClaimOut] = Field(default_factory=list)
    notices: list[NoticeOut] = Field(default_factory=list)
    verification_issues: list[VerificationIssueOut] = Field(default_factory=list)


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
    answer_policy: str | None = None
    contract: str | None = None


class IdentifyResponse(BaseModel):
    request_id: str
    decision: DecisionOut
    visual_evidence: list[ImageEvidenceOut]
    versions: VersionsOut
    timings_ms: dict[str, float]
    site_hint: SiteHintOut | None = None
    coverage_flags: list[str] = Field(default_factory=list)


class QuestionOut(BaseModel):
    """How the question was read (added in contract 1.2.0, tourism product T2). Present only when the request
    named a ``locale``. A question in French, Spanish or Arabic is matched against a closed list of question
    types; ``query`` is the English question the sources were searched and answered with. Nothing is
    translated: the answer quotes the same English sources, with the same citations, as in English."""

    locale: str
    status: str
    """``as_asked`` (English), ``overview``, ``interpreted``, ``english`` (written in English on a page in
    another language), ``not_understood`` or ``ambiguous``. The last two are not answered."""
    intent: str | None = None
    dimension: str | None = None
    weekdays: list[int] = Field(default_factory=list)
    """Days of the week the question names, 0 = Monday."""
    mentioned_landmark_ids: list[str] = Field(default_factory=list)
    query: str | None = None
    unrecognized_words: int = 0
    """How many words of the question were not understood (the words themselves are never echoed)."""
    lexicon_version: str | None = None
    review: str
    """``source`` for English; ``draft`` while no fluent reader has reviewed the language's phrasings."""


class AskResponse(IdentifyResponse):
    text_evidence: list[TextEvidenceOut]
    answer: AnswerOut
    question: QuestionOut | None = None


__all__ = ["UnsupportedConfigurationError", "check_settings", "create_app"]

GUEST_PURGE_SECONDS: Final = 3600.0
"""While the service runs, expired guest figures are deleted this often, whatever requests arrive (T6 final
review F3): an expired figure stays in the file about an hour after its last kept day, unless a deletion
fails; the next turn tries again (post-fix review C-4)."""


def create_app(
    get_pipeline: Callable[[], SlicePipeline],
    settings: Settings,
    *,
    allowed_hosts: Collection[str] | None = None,
    lexicon: QuestionLexicon | None = None,
    portal_store: PortalStore | None = None,
    guest_origin: str = DEFAULT_ORIGIN,
    guest_purge_seconds: float = GUEST_PURGE_SECONDS,
) -> FastAPI:
    """The v1 application. ``allowed_hosts`` (``serve`` passes the loopback names) installs the guard that
    refuses other ``Host`` headers and cross-site uploads. ``lexicon`` (by default read from the settings,
    fail-closed) interprets questions asked in French, Spanish and Arabic. ``guest_origin`` is the loopback
    address guest guides are previewed at (``serve`` passes its own; anything else is refused). While the
    application runs (its lifespan), expired guest figures are deleted every ``guest_purge_seconds``."""
    check_settings(settings)
    environment = Environment(settings.environment)
    if environment in STRICT_ENVIRONMENTS:
        # staging and production answer the loopback names and, in production, the public host name only:
        # never a server built without the host guard (tourism product T7, fail closed)
        expected = LOOPBACK_NAMES | ({settings.public_host} if settings.public_host else frozenset())
        if allowed_hosts is None or frozenset(host.lower() for host in allowed_hosts) != expected:
            raise UnsupportedConfigurationError(
                "allowed_hosts: staging and production answer the loopback names and, in production, the "
                "public host only"
            )
    if not guest_purge_seconds > 0:  # each turn sleeps first: a positive interval only (narrow check D-F1)
        raise ValueError("guest_purge_seconds must be positive")
    question_lexicon = lexicon if lexicon is not None else load_question_lexicon(settings)
    interpreters: dict[int, tuple[SlicePipeline, QuestionInterpreter]] = {}

    def interpreter(active: SlicePipeline) -> QuestionInterpreter:
        """One interpreter per pipeline object, built once (its alias table compiles its patterns)."""
        cached = interpreters.get(id(active))
        if cached is None or cached[0] is not active:
            cached = (active, interpreter_for(active, question_lexicon))
            interpreters.clear()
            interpreters[id(active)] = cached
        return cached[1]

    # The multipart parser logs malformed bodies with byte values taken from them: not to the console.
    logging.getLogger("python_multipart").setLevel(logging.ERROR)
    app = FastAPI(
        title="Blitz: Eye of Ra",
        version=API_CONTRACT_VERSION,
        summary="Egyptian landmark recognition with grounded, cited answers (research demonstration).",
        description=_DESCRIPTION,
        openapi_url=OPENAPI_PATH,
        docs_url=None,
        redoc_url=None,
        openapi_tags=_TAGS,
        responses=GENERAL_ERROR_RESPONSES,
        redirect_slashes=False,  # a redirect would be built from the Host header of the request
        lifespan=lambda _app: purging_guest_figures(),
    )
    max_request_bytes = settings.max_image_bytes + MULTIPART_OVERHEAD_BYTES
    # Starlette moves an uploaded file to a temporary file on disk once it passes this size. Raising it to
    # the largest accepted upload keeps every photograph in memory until the request ends.
    MultiPartParser.spool_max_size = max(MultiPartParser.spool_max_size, max_request_bytes)
    admission = UploadAdmission(
        processing=settings.max_concurrent_inference,
        waiting=settings.max_waiting_uploads,
        wait_seconds=settings.upload_wait_seconds,
        work_seconds=settings.processing_timeout_seconds,
        body_seconds=settings.upload_body_seconds,
    )
    app.state.admission = admission
    metrics = ServiceMetrics()
    app.state.metrics = metrics
    # The middleware added last is the outermost: request id, headers and log line; the host guard; the
    # last-resort 500; the admission of uploads (before their body is read); the partner portal's gate; the
    # body limit.
    # the partner portal's JSON bodies are small: refused above 16 KiB before anything is parsed (T5)
    app.add_middleware(BodyLimitMiddleware, max_bytes=PORTAL_MAX_BODY_BYTES, path_prefix=f"{PORTAL_PREFIX}/")
    # a guest's event is smaller still: refused above 1 KiB, and its body must arrive in time (T6)
    app.add_middleware(BodyLimitMiddleware, max_bytes=GUEST_MAX_BODY_BYTES, path_prefix=f"{GUEST_PREFIX}/")
    app.add_middleware(GuestBodyDeadlineMiddleware, prefix=f"{GUEST_PREFIX}/")
    app.add_middleware(BodyLimitMiddleware, max_bytes=max_request_bytes)
    # the portal's gate decides (portal on, token, limits, account) before any portal body is read (T5)
    portal_gate = PortalGate()
    app.add_middleware(PortalGateMiddleware, gate=portal_gate, prefix=f"{PORTAL_PREFIX}/")
    app.add_middleware(AdmissionMiddleware, admission=admission)
    app.add_middleware(UnhandledErrorMiddleware)
    if allowed_hosts is not None:
        app.add_middleware(HostGuardMiddleware, allowed_hosts=allowed_hosts)
    profile_headers = (
        (("Strict-Transport-Security", HSTS_VALUE),) if environment is Environment.PRODUCTION else ()
    )
    app.add_middleware(
        RequestContextMiddleware, observe=metrics.record_request, extra_headers=profile_headers
    )
    install_error_handlers(app)
    install_ui(app)
    decoder = make_upload_decoder(settings)
    store = make_store(settings)
    logged_reasons: set[str] = set()

    def unavailable() -> ApiError:
        return ApiError(
            status.HTTP_503_SERVICE_UNAVAILABLE, PIPELINE_UNAVAILABLE, PIPELINE_UNAVAILABLE_DETAIL
        )

    def log_unavailable(reason: str) -> None:
        # The reason may name local paths: it goes to the log, once, and never to a client.
        if reason not in logged_reasons:
            logged_reasons.add(reason)
            logger.warning("pipeline unavailable: %s", redact_paths(reason))

    def pipeline() -> SlicePipeline:
        try:
            return get_pipeline()
        except PipelineUnavailableError as exc:
            log_unavailable(str(exc))
            raise unavailable() from exc

    def catalogue(active: SlicePipeline) -> tuple[CatalogueEntry, ...]:
        try:
            return active.catalogue
        except DomainError as exc:  # the gallery holds an identity the registry cannot describe
            log_unavailable(f"catalogue: {exc}")
            raise unavailable() from exc

    @lru_cache(maxsize=THUMBNAIL_CACHE_SIZE)
    def reduced_copy(image_id: str) -> bytes:
        return store.thumbnail(image_id, THUMBNAIL_MAX_SIDE)  # a failure raises and is not cached

    def thumbnail_url(image_id: str) -> str | None:
        if settings.evidence_thumbnails and store.exists(image_id):
            return THUMBNAIL_PATH.format(image_id=image_id)
        return None

    def visual(result: PipelineResult) -> list[ImageEvidenceOut]:
        return [
            ImageEvidenceOut(**_image_evidence(item), thumbnail_url=thumbnail_url(item.image_id))
            for item in result.pack.visual
        ]

    def locale_of(raw: str | None) -> Locale | None:
        if raw is None:
            return None
        try:
            return Locale(raw)
        except ValueError as exc:
            raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_REQUEST, LOCALE_DETAIL) from exc

    def question_of(raw: str | None) -> str | None:
        too_long = ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            INVALID_QUESTION,
            f"The question exceeds {settings.max_question_chars} characters.",
        )
        if raw is not None and len(raw) > QUESTION_SCAN_FACTOR * settings.max_question_chars:
            raise too_long
        try:
            return sanitize_question(raw, settings.max_question_chars)
        except DomainError as exc:
            raise too_long from exc

    # The partner portal (tourism product T5): its routes always exist, so that the contract does not depend
    # on configuration; off, they answer 404. Its itineraries hold only landmarks this service recognises.
    secret = portal_secret(settings)
    active_portal: PortalService | None = None
    portal_store_in_use: PortalStore | None = None
    active_guest: GuestService | None = None
    portal_broken = False

    def supported() -> frozenset[str]:
        return frozenset(entry.landmark.id for entry in catalogue(pipeline()))

    if secret is not None:
        try:
            store_of_portal = portal_store if portal_store is not None else make_portal_store(settings)
        except PORTAL_UNAVAILABLE_ERRORS as exc:
            logger.warning("partner portal unavailable: %s", redact_paths(str(exc)))
            portal_broken = True
        else:
            portal_store_in_use = store_of_portal
            active_portal = PortalService(
                store_of_portal,
                supported_landmarks=supported,
                guest_origin=guest_origin,
                kept_days=settings.guest_retention_days,
            )
            # guest guides (T6) use the same store, through its guest transactions only
            active_guest = GuestService(
                store_of_portal, supported_landmarks=supported, kept_days=settings.guest_retention_days
            )
            try:
                # figures past their retention are deleted when the service starts, not only when figures are
                # counted or read (T6 review F2); a store that cannot do it closes the portal
                active_guest.purge()
            except PORTAL_UNAVAILABLE_ERRORS as exc:
                logger.warning("partner portal unavailable: %s", redact_paths(str(exc)))
                portal_broken = True

    def portal_service() -> PortalService | None:
        if portal_broken:
            raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, PORTAL_UNAVAILABLE, PORTAL_UNAVAILABLE_DETAIL)
        return active_portal

    def guest_service() -> GuestService | None:
        if portal_broken:
            raise ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, PORTAL_UNAVAILABLE, PORTAL_UNAVAILABLE_DETAIL)
        return active_guest

    async def purge_regularly(guests: GuestService) -> None:
        """Retention is enforced while the service runs, not only when figures are counted or read (T6
        final review F3). Any failure of one turn is logged by its type only and tried again at the next: the
        loop ends only when the application stops (post-fix review C-2)."""
        while True:
            await asyncio.sleep(guest_purge_seconds)
            try:
                await run_in_threadpool(guests.purge)
            except Exception as exc:  # logged by its type; retention must not stop silently
                logger.warning("expired guest figures not deleted this time: %s", type(exc).__name__)

    @contextlib.asynccontextmanager
    async def purging_guest_figures() -> AsyncIterator[None]:
        task = None if active_guest is None else asyncio.create_task(purge_regularly(active_guest))
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    install_portal(
        app,
        gate=portal_gate,
        service=portal_service,
        secret=lambda: secret,
        limiter=PortalLimiter(settings.portal_requests_per_minute, settings.portal_writes_per_minute),
        max_token_minutes=settings.portal_token_max_minutes,
        unavailable=PORTAL_UNAVAILABLE_ERRORS,
        qr=qr_code,
    )
    install_guest(
        app,
        service=guest_service,
        # per guide, and ten times as many for all guides of one organisation (final review F2)
        limiter=GuestLimiter(settings.guest_events_per_minute, settings.guest_events_per_minute * 10),
        kept_days=settings.guest_retention_days,
        unavailable=PORTAL_UNAVAILABLE_ERRORS,
    )

    @app.get("/v1/health", response_model=HealthOut, tags=["service"], summary="Liveness")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def operator_request(request: Request) -> bool:
        """A request of the operator: from this machine and, in staging and production, addressed to a
        loopback name. The TLS proxy runs on this machine too, so its forwarded requests come from a
        loopback client; they carry the public host name and are refused (tourism product T7)."""
        client = request.client.host if request.client else ""
        if client not in LOOPBACK_CLIENTS:
            return False
        if environment in STRICT_ENVIRONMENTS:
            hosts = request.headers.getlist("host")  # exactly one, as the host guard reads it (T7 review F1)
            return len(hosts) == 1 and host_name(hosts[0].encode("latin-1")) in LOOPBACK_NAMES
        return True

    @app.get(
        "/v1/ready",
        response_model=ReadyOut,
        tags=["service"],
        summary="Readiness, for the operator on this machine",
        responses={
            status.HTTP_404_NOT_FOUND: {
                "model": ErrorResponse,
                "description": "Not a request of the operator on this machine (`not_found`).",
            },
            status.HTTP_503_SERVICE_UNAVAILABLE: {
                "model": ErrorResponse,
                "description": "A part the service needs is unavailable (`not_ready`); `errors` names each "
                "part (`pipeline`, `portal`), never why.",
            },
        },
    )
    def ready(request: Request) -> ReadyOut:
        if not operator_request(request):
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, "There is nothing at this address.")
        try:
            get_pipeline()
            pipeline_state = "ok"
        except PipelineUnavailableError as exc:
            log_unavailable(str(exc))
            pipeline_state = "unavailable"
        except Exception as exc:  # any other failure is not ready either; logged by its type (T7 review F6)
            logger.warning("pipeline unavailable: %s", type(exc).__name__)
            pipeline_state = "unavailable"
        portal_state = "off"
        if portal_broken:
            portal_state = "unavailable"
        elif portal_store_in_use is not None:
            try:
                with portal_store_in_use.transaction(write=False):
                    portal_state = "ok"
            except PORTAL_UNAVAILABLE_ERRORS as exc:
                logger.warning("partner portal unavailable: %s", type(exc).__name__)
                portal_state = "unavailable"
        guides = "on" if active_guest is not None and portal_state == "ok" else "off"
        missing = [
            part
            for part, state in (("pipeline", pipeline_state), ("portal", portal_state))
            if state == "unavailable"
        ]
        if missing:
            raise ApiError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                NOT_READY,
                NOT_READY_DETAIL,
                errors=[
                    FieldErrorOut(location=part, message="unavailable", type="readiness") for part in missing
                ],
            )
        return ReadyOut(
            status="ready",
            environment=environment.value,
            pipeline=pipeline_state,
            portal=portal_state,
            guest_guides=guides,
        )

    @app.get(
        "/v1/version",
        response_model=VersionsOut,
        responses=PIPELINE_ERROR_RESPONSES,
        tags=["service"],
        summary="Model, index, dataset and policy versions",
    )
    def version() -> VersionsOut:
        return _versions(pipeline())

    @app.get(
        "/v1/metrics",
        response_model=MetricsOut,
        tags=["service"],
        summary="Counters of the service, for a client on this machine",
        responses={
            status.HTTP_404_NOT_FOUND: {
                "model": ErrorResponse,
                "description": "The client is not on this machine (`not_found`).",
            }
        },
    )
    def metrics_route(request: Request) -> MetricsOut:
        # Only the operator on this machine reads them (the service listens on the loopback interface; in
        # staging and production, the TLS proxy's forwarded requests are refused as well: T7).
        if not operator_request(request):
            raise ApiError(status.HTTP_404_NOT_FOUND, NOT_FOUND, "There is nothing at this address.")
        load = {
            "admitted": admission.admitted,
            "processing": admission.busy,
            "capacity": admission.capacity,
            "processing_limit": admission.processing,
        }
        return MetricsOut(**metrics.snapshot(load))

    @app.get("/v1/limits", response_model=LimitsOut, tags=["service"], summary="Upload and question limits")
    def limits() -> LimitsOut:
        return LimitsOut(
            max_image_bytes=settings.max_image_bytes,
            max_image_pixels=settings.max_image_pixels,
            max_request_bytes=max_request_bytes,
            allowed_image_types=list(settings.allowed_mime_types),
            max_question_chars=settings.max_question_chars,
            images_persisted=False,
            max_webp_image_pixels=max(1, settings.max_image_pixels // WEBP_PIXEL_SHARE),
            max_processing_side=settings.max_decoded_side,
            model_input_side=settings.encoder_image_size,
            max_concurrent_processing=admission.processing,
            max_waiting_uploads=admission.waiting,
            retry_after_seconds=RETRY_AFTER_SECONDS,
        )

    @app.get(
        "/v1/landmarks",
        response_model=LandmarkListResponse,
        responses=PIPELINE_ERROR_RESPONSES,
        tags=["catalogue"],
        summary="The landmarks this service can recognise",
    )
    def landmarks() -> LandmarkListResponse:
        active = pipeline()
        entries = catalogue(active)
        return LandmarkListResponse(
            dataset_version=active.policy_metadata.get("dataset_dataset_version"),
            count=len(entries),
            landmarks=[LandmarkOut(**_landmark(entry)) for entry in entries],
        )

    @app.get(
        "/v1/landmarks/{landmark_id}",
        response_model=LandmarkDetailOut,
        responses={
            status.HTTP_404_NOT_FOUND: {
                "model": ErrorResponse,
                "description": "No supported landmark has this id (`landmark_not_found`).",
            },
            status.HTTP_422_UNPROCESSABLE_CONTENT: {
                "model": ErrorResponse,
                "description": "The id is not a landmark id (`invalid_request`).",
            },
            **PIPELINE_ERROR_RESPONSES,
        },
        tags=["catalogue"],
        summary="One supported landmark with its text sources",
    )
    def landmark(
        landmark_id: Annotated[str, Path(pattern="^lm_[a-z0-9_]{1,80}$", description="A landmark id.")],
    ) -> LandmarkDetailOut:
        entry = find_entry(catalogue(pipeline()), landmark_id)
        if entry is None:
            raise ApiError(
                status.HTTP_404_NOT_FOUND,
                LANDMARK_NOT_FOUND,
                "This service does not recognise a landmark with this id. GET /v1/landmarks lists the "
                "supported ones.",
            )
        return LandmarkDetailOut(
            **_landmark(entry),
            sources=[
                SourceOut(
                    doc_id=source.doc_id,
                    title=source.title,
                    publisher=source.publisher,
                    kind=source.kind,
                    url=source.url,
                    license=source.license,
                    scope=source.scope,
                    retrieved_at=source.retrieved_at or None,
                )
                for source in entry.sources
            ],
        )

    @app.get(
        THUMBNAIL_PATH,
        response_class=Response,
        responses={
            status.HTTP_200_OK: {
                "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}},
                "description": f"A JPEG no larger than {THUMBNAIL_MAX_SIDE} pixels on its longer side.",
            },
            status.HTTP_404_NOT_FOUND: {
                "model": ErrorResponse,
                "description": "No reduced copy is served for this id (`evidence_image_not_found`).",
            },
            status.HTTP_422_UNPROCESSABLE_CONTENT: {
                "model": ErrorResponse,
                "description": "The id is not an image id (`invalid_request`).",
            },
            **PIPELINE_ERROR_RESPONSES,
        },
        tags=["evidence"],
        summary="A reduced copy of a reference photograph",
        description="Served for any photograph of the gallery whose license and attribution passed "
        "validation, and only when the service is configured to serve them. Display it with the "
        "attribution, the license and the source link of the evidence item it belongs to.",
    )
    def evidence_image(
        image_id: Annotated[str, Path(pattern="^img_[0-9a-f]{16}$", description="A gallery image id.")],
    ) -> Response:
        missing = ApiError(
            status.HTTP_404_NOT_FOUND,
            EVIDENCE_IMAGE_NOT_FOUND,
            "No reduced copy is served for this image id.",
        )
        if not settings.evidence_thumbnails or pipeline().evidence_provenance(image_id) is None:
            raise missing
        try:
            data = reduced_copy(image_id)
        except ImageInputError as exc:  # no file on this machine, or one that cannot be read
            raise missing from exc
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.post(
        "/v1/identify",
        response_model=IdentifyResponse,
        responses=IDENTIFY_ERROR_RESPONSES,
        tags=["recognition"],
        summary="Identify the landmark in a photograph, or say that it is unknown",
    )
    async def identify(
        request: Request,
        image: Annotated[UploadFile, File(description="The photograph, once (see GET /v1/limits).")],
    ) -> IdentifyResponse:
        started = time.perf_counter()
        await _require_single_parts(request)
        async with admission.slot() as lease:
            decoded = await _read_image(
                image, decoder, settings, request_id_of(request.scope), lease, metrics
            )
            active = await lease.run(pipeline)
            result = await _measured(metrics, "recognise", lease, active.answer, decoded, None)
            del decoded
        request.state.decision = _decision_label(result.decision)
        return IdentifyResponse(
            request_id=request_id_of(request.scope),
            decision=_decision(result.decision),
            visual_evidence=visual(result),
            versions=_versions(active),
            timings_ms={"total": (time.perf_counter() - started) * 1000},
            site_hint=_site_hint(result),
            coverage_flags=sorted(result.pack.coverage_flags),
        )

    @app.post(
        "/v1/ask",
        response_model=AskResponse,
        responses=ASK_ERROR_RESPONSES,
        tags=["recognition"],
        summary="Identify the landmark and answer a question about it from cited evidence",
    )
    async def ask(
        request: Request,
        image: Annotated[UploadFile, File(description="The photograph, once (see GET /v1/limits).")],
        question: Annotated[
            str | None,
            Form(description="A question about the landmark. Without one the answer is an overview."),
        ] = None,
        locale: Annotated[
            str | None,
            Form(
                description=(
                    "The language the question is written in: en, fr, es or ar (added in contract 1.2.0). "
                    "Without it the question is read as English, as before."
                )
            ),
        ] = None,
    ) -> AskResponse:
        started = time.perf_counter()
        await _require_single_parts(request)
        asked = question_of(question)
        requested = locale_of(locale)
        interpretation: QuestionInterpretation | None = None
        async with admission.slot() as lease:
            decoded = await _read_image(
                image, decoder, settings, request_id_of(request.scope), lease, metrics
            )
            active = await lease.run(pipeline)
            # The question is within the limit, so an error here is a fault of the service, not of the
            # request: it is answered as an internal error and its text goes nowhere.
            if requested is None:
                result = await _measured(metrics, "recognise", lease, active.answer, decoded, asked)
            else:
                interpretation = interpreter(active).interpret(asked, requested)
                result = await _measured(
                    metrics, "recognise", lease, _answer_in_locale, active, decoded, interpretation
                )
            del decoded
        request.state.decision = _decision_label(result.decision)
        elapsed_ms = (time.perf_counter() - started) * 1000
        return _ask_response(
            result,
            active,
            visual(result),
            request_id_of(request.scope),
            elapsed_ms,
            interpretation,
            question_lexicon,
        )

    return app


async def _require_single_parts(request: Request) -> None:
    """One image and at most one question: a second part of either name would be dropped silently."""
    form = await request.form()  # the form the framework has already parsed for this request
    if any(len(form.getlist(name)) > 1 for name in ("image", "question", "locale")):
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, INVALID_REQUEST, DUPLICATE_PARTS_DETAIL)


async def _read_image(
    upload: UploadFile,
    decoder: PillowDecoder,
    settings: Settings,
    request_id: str,
    lease: Lease,
    metrics: ServiceMetrics,
) -> DecodedImage:
    data = await upload.read(settings.max_image_bytes + 1)
    if not data:
        raise ApiError(status.HTTP_400_BAD_REQUEST, INVALID_IMAGE, "The uploaded file is empty.")
    try:
        decoded: DecodedImage
        decoded, _mime = await _measured(metrics, "decode", lease, decoder.decode, data)
    except ImageInputError as exc:
        refusal = _image_error(exc, settings)
        # What an operator needs and nothing the client sent: the code, and the kind or the type of the
        # cause (a decoder failure such as struct.error stays visible as its type).
        cause = type(exc.__cause__).__name__ if exc.__cause__ is not None else exc.kind.value
        logger.info("upload refused", extra={"request_id": request_id, "code": refusal.code, "cause": cause})
        raise refusal from exc
    return decoded


async def _measured(
    metrics: ServiceMetrics, stage: str, lease: Lease, function: Callable[..., Any], *arguments: Any
) -> Any:
    """``lease.run`` with its outcome and duration counted (``metrics``): what ended it, never what it
    read."""
    started = time.perf_counter()
    outcome = "failed"
    try:
        result = await lease.run(function, *arguments)
    except ImageInputError as exc:
        outcome = f"refused:{exc.kind.value}"
        raise
    except ApiError as exc:
        outcome = exc.code  # processing_timeout
        raise
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    else:
        outcome = "succeeded"
        return result
    finally:
        metrics.record_stage(stage, outcome, time.perf_counter() - started)


LOOPBACK_CLIENTS: Final = frozenset({"127.0.0.1", "::1"})
LOOPBACK_NAMES: Final = frozenset({"127.0.0.1", "localhost", "::1"})
"""The ``Host`` names of an operator's request in staging and production (T7)."""


def _decision_label(decision: RecognitionDecision) -> str:
    """The decision as the request log line shows it: a status and, for an abstention, its reason. No
    landmark and no score: the log is not a record of what a photograph showed."""
    if isinstance(decision, Unknown):
        return f"unknown:{decision.reason.value}"
    return "identified"


def _bytes_text(count: int) -> str:
    """The limit as a person reads it, never rounded below the limit (400,000 bytes is 390.6 KB)."""
    if count >= _BYTES_PER_MB:
        return f"{count / _BYTES_PER_MB:.4g} MB"
    if count >= _BYTES_PER_KB:
        return f"{count / _BYTES_PER_KB:.4g} KB"
    return f"{count} bytes"


def _pixels_text(count: int) -> str:
    if count >= _PIXELS_PER_MP:
        return f"{count / _PIXELS_PER_MP:.4g} megapixels"
    return f"{count} pixels"


def _image_error(error: ImageInputError, settings: Settings) -> ApiError:
    kind = error.kind
    accepted = ", ".join(mime.rpartition("/")[2].upper() for mime in settings.allowed_mime_types)
    if kind is ImageProblem.TOO_MANY_BYTES:
        return ApiError(
            status.HTTP_413_CONTENT_TOO_LARGE,
            IMAGE_TOO_LARGE,
            f"The image is larger than {_bytes_text(settings.max_image_bytes)}.",
        )
    if kind is ImageProblem.TOO_MANY_PIXELS:
        return ApiError(
            status.HTTP_413_CONTENT_TOO_LARGE,
            IMAGE_TOO_MANY_PIXELS,
            f"The image has more than "
            f"{_pixels_text(error.limit if error.limit is not None else settings.max_image_pixels)}"
            + (" (WebP images: half the limit)." if _is_webp_limit(error, settings) else "."),
        )
    if kind is ImageProblem.TOO_MUCH_METADATA:
        return ApiError(
            status.HTTP_400_BAD_REQUEST,
            INVALID_IMAGE,
            "The image carries more embedded metadata than is accepted. Save it again without its metadata.",
        )
    if kind is ImageProblem.UNSUPPORTED_PIXEL_FORMAT:
        return ApiError(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            UNSUPPORTED_PIXEL_FORMAT,
            "This image is 16-bit greyscale, which is not accepted. Save it as an 8-bit image.",
        )
    if kind is ImageProblem.UNSUPPORTED_TYPE:
        return ApiError(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            UNSUPPORTED_IMAGE_TYPE,
            f"This image type is not accepted. Accepted types: {accepted}.",
        )
    return ApiError(
        status.HTTP_400_BAD_REQUEST,
        INVALID_IMAGE,
        f"The file could not be read as an image. Accepted types: {accepted}.",
    )


def _is_webp_limit(error: ImageInputError, settings: Settings) -> bool:
    return error.limit is not None and error.limit == max(1, settings.max_image_pixels // WEBP_PIXEL_SHARE)


def _landmark(entry: CatalogueEntry) -> dict[str, Any]:
    landmark = entry.landmark
    return {
        "id": landmark.id,
        "name_en": landmark.name_en,
        "name_ar": landmark.name_ar,
        "aliases_en": list(landmark.aliases_en),
        "kind": landmark.kind,
        "era": landmark.era,
        "site": PlaceOut(id=entry.site.id, name_en=entry.site.name_en, name_ar=entry.site.name_ar),
        "region": PlaceOut(id=entry.region.id, name_en=entry.region.name_en, name_ar=entry.region.name_ar),
        "reference_images": entry.reference_images,
        "text_sources": len(entry.sources),
        "validation_status": landmark.validation_status.value,
        "location": _location(entry.location),
    }


def _location(location: LandmarkLocation | None) -> LocationOut | None:
    if location is None:
        return None
    source = location.source
    return LocationOut(
        latitude=location.latitude,
        longitude=location.longitude,
        scope=location.scope,
        item=location.item,
        format_decimals=location.format_decimals,
        source_document=source.doc_id,
        source_title=source.title,
        source_publisher=source.publisher,
        source_url=source.url,
        source_license=source.license,
        retrieved_at=source.retrieved_at or None,
        independent_sources=location.independent_sources,
        validation=location.validation,
    )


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
        answer_policy=meta.get("answer_policy"),
        contract=API_CONTRACT_VERSION,
    )


def _verification(verdict: ClaimVerdict) -> ClaimVerificationOut:
    return ClaimVerificationOut(
        citation_validity=verdict.citation_validity.value,
        verbatim_integrity=verdict.verbatim_integrity.value,
        entity_scope=verdict.entity_scope.value,
        question_relevance=verdict.question_relevance.value,
        temporal_support=verdict.temporal_support.value,
        factual_support=verdict.factual_support.value,
        outcome=verdict.outcome.value,
        reason=verdict.reason,
    )


def _claims(result: PipelineResult) -> list[ClaimOut]:
    """The claims of the answer that was sent (rejected ones were removed before this point), each with
    the verifier's results for it."""
    labels = result.answer.labels
    verdicts = result.claim_verdicts
    return [
        ClaimOut(
            sentence_index=index,
            kind=claim.kind.value,
            subject_landmark_id=claim.subject_landmark_id,
            labels=list(claim.labels),
            evidence_ids=[labels[label] for label in claim.labels if label in labels],
            quote=claim.quote,
            listing=claim.listing,
            time_sensitive=claim.time_sensitive,
            as_of=claim.as_of,
            disputed=claim.disputed,
            scope=claim.scope,
            source_doc_ids=list(claim.source_doc_ids),
            source_class=claim.source_class,
            corroborated_by=list(claim.corroborated_by),
            contradicted_by=list(claim.contradicted_by),
            verification=_verification(verdicts[index]) if index < len(verdicts) else None,
        )
        for index, claim in enumerate(result.answer.claims)
    ]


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


def _answer_in_locale(
    pipeline: SlicePipeline, image: DecodedImage, interpretation: QuestionInterpretation
) -> PipelineResult:
    return answer_interpreted(lambda query: pipeline.answer(image, query), interpretation)


def _question(
    interpretation: QuestionInterpretation | None, lexicon: QuestionLexicon, identified: bool
) -> QuestionOut | None:
    """How the question was read. For a photograph that was not identified no source was searched: the English
    form and the landmarks the question named are left out, so that no landmark is named beside an unknown."""
    if interpretation is None:
        return None
    language = lexicon.locales.get(interpretation.locale)
    return QuestionOut(
        locale=interpretation.locale.value,
        status=interpretation.status.value,
        intent=interpretation.intent.value if interpretation.intent else None,
        dimension=interpretation.dimension,
        weekdays=list(interpretation.weekdays),
        mentioned_landmark_ids=list(interpretation.mentioned) if identified else [],
        query=interpretation.query if identified else None,
        unrecognized_words=interpretation.unrecognized,
        lexicon_version=interpretation.lexicon_version,
        review=language.review if language is not None else "source",
    )


def _ask_response(
    result: PipelineResult,
    active: SlicePipeline,
    visual_evidence: list[ImageEvidenceOut],
    request_id: str,
    elapsed_ms: float,
    interpretation: QuestionInterpretation | None = None,
    lexicon: QuestionLexicon | None = None,
) -> AskResponse:
    answer = result.answer
    return AskResponse(
        question=(
            _question(interpretation, lexicon, isinstance(result.decision, Identified))
            if lexicon is not None
            else None
        ),
        request_id=request_id,
        decision=_decision(result.decision),
        visual_evidence=visual_evidence,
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
            text_with_notices=answer.full_text,
            sentences=list(answer.sentences),
            citations=[
                CitationOut(label=c.label, evidence_id=c.evidence_id, sentence_index=c.sentence_index)
                for c in answer.citations
            ],
            abstained=answer.abstained,
            abstain_reason=answer.abstain_reason,
            lang=answer.lang,
            status=answer.status.value,
            question_intent=answer.question_intent,
            claims=_claims(result),
            notices=[NoticeOut(code=notice.code, text=notice.text) for notice in answer.notices],
            verification_issues=[
                VerificationIssueOut(code=issue.code, message=issue.message, location=issue.location)
                for issue in result.verification
            ],
        ),
        versions=_versions(active),
        timings_ms={"total": elapsed_ms},
    )
