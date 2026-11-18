"""Typed runtime settings (ARCHITECTURE.md §6). Environment variables use the ``EYE_OF_RA_`` prefix.

Defaults are the secure choice: user images are never persisted, EXIF is stripped, input sizes are bounded,
and binaries live in git-ignored directories (``data/store``, ``artifacts``) or outside the repository.
Unknown ``EYE_OF_RA_*`` variables are rejected to surface typos.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT: Final = Path(__file__).resolve().parents[3]
ENV_PREFIX: Final = "EYE_OF_RA_"
# Variables that gate optional test runs (README); the tests read them, Settings never does.
TEST_GATE_VARIABLES: Final = frozenset({f"{ENV_PREFIX}RUN_MODEL_TESTS"})
IGNORED_BINARY_DIRS: Final = (REPOSITORY_ROOT / "data" / "store", REPOSITORY_ROOT / "artifacts")
_LOG_LEVELS: Final = frozenset({"DEBUG", "INFO", "WARNING", "ERROR"})
_DEFAULT_MAX_IMAGE_BYTES: Final = 20 * 1024 * 1024
_DEFAULT_MAX_IMAGE_PIXELS: Final = 24_000_000
_DEFAULT_MAX_DECODED_SIDE: Final = 3072
PORTAL_IDENTITIES: Final = frozenset({"off", "fake"})
ENVIRONMENTS: Final = frozenset({"development", "test", "staging", "production"})
"""The deployment profiles (``domain.deployment.Environment``; a test keeps the two lists equal)."""
PORTAL_MIN_SECRET_BYTES: Final = 32
# The image limits are ceilings as well as defaults (Milestone 11, D-038): a setting may lower them, never
# raise them above what the memory measurements of reports/milestone_10_api_demo.md cover.


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX, env_file=".env", env_file_encoding="utf-8", extra="forbid", frozen=True
    )

    registry_path: Path = Path("data/landmarks.json")
    manifest_schema_path: Path = Path("data/manifest.schema.json")
    slice_spec_path: Path = Path("data/slice/slice-0.2.0.json")
    manifests_dir: Path = Path("data/manifests")
    corpus_dir: Path = Path("data/corpus")
    corpus_sources_path: Path = Path("data/corpus/sources.json")
    question_lexicon_path: Path = Path("data/multilingual/question_lexicon.json")
    text_retriever: str = "hybrid"
    max_question_chars: int = Field(default=500, gt=0, le=500)
    fusion_policy: str = "diverse"
    visual_max_per_group: int = Field(default=2, gt=0)
    answer_policy: str = "grounded"
    text_evidence_k: int = Field(default=3, gt=0, le=20)
    max_answer_claims: int = Field(default=2, gt=0, le=5)
    visitor_info_max_age_days: int = Field(default=1095, gt=0)
    answer_intent_evidence: bool = True
    image_store_dir: Path = REPOSITORY_ROOT / "data" / "store"
    artifacts_dir: Path = REPOSITORY_ROOT / "artifacts"
    encoder_model: str = "vit_small_patch14_dinov2.lvd142m"
    encoder_revision: str = Field(
        default="4610ca143709d58a633b6397a74412c2c3842454", pattern=r"^[0-9a-f]{40}$"
    )
    """The Hugging Face commit of the weights of ``encoder_model``: the revision the local cache filed them
    under when they were downloaded (2026-11-09, ``refs/main``). The service and the commands that build or
    evaluate with this encoder (``build-gallery``, ``calibrate``, ``evaluate-slice``, ``embed-splits``) load
    this commit only; the service also checks the bytes against the checksum recorded with the gallery. The
    commit belongs to the default model: another ``encoder_model`` needs its own commit, or nothing loads.
    Whether the upstream file of this commit has the recorded checksum is not verified offline (Milestone 11,
    D-038, D-Q36)."""
    encoder_image_size: int = Field(default=224, ge=14, le=518)
    commons_user_agent: str = (
        "BlitzEyeOfRa/0.4 (independent research project; https://github.com/Valkyiri/Blitz-Eye-Of-Ra)"
    )
    log_level: str = "INFO"
    persist_user_images: bool = False
    strip_exif: bool = True
    max_image_bytes: int = Field(default=_DEFAULT_MAX_IMAGE_BYTES, gt=0, le=_DEFAULT_MAX_IMAGE_BYTES)
    max_image_pixels: int = Field(default=_DEFAULT_MAX_IMAGE_PIXELS, gt=0, le=_DEFAULT_MAX_IMAGE_PIXELS)
    """Uploads above this are refused before any pixel is decoded. 24 megapixels admits the photographs
    of current phones (12 and 24 megapixels) and most cameras; a 24-megapixel decode needs about 100 MB
    for JPEG and PNG and about 470 MB for WebP (reports/milestone_10_api_demo.md)."""
    max_decoded_side: int = Field(default=_DEFAULT_MAX_DECODED_SIDE, ge=224, le=_DEFAULT_MAX_DECODED_SIDE)
    """An upload whose longer side exceeds this is reduced to fit before recognition. Every stored image
    of the gallery, calibration and validation splits is smaller (2916 pixels at most), so recognition
    of the evaluated images is unchanged; the encoder itself works at 224 pixels."""
    max_concurrent_inference: int = Field(default=2, ge=1, le=2)
    """How many uploads are decoded or recognised at the same time (at most two: the memory bound of
    D-037 assumes two); further admitted uploads wait."""
    max_waiting_uploads: int = Field(default=4, ge=0, le=16)
    """How many admitted uploads may wait for processing. An upload beyond processing plus waiting is
    refused at once with 503 ``overloaded`` and ``Retry-After``, before its body is read (D-038)."""
    upload_wait_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    """How long an admitted upload may wait for processing before it is answered 503 ``overloaded``."""
    upload_body_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    """How long the body of an upload may take to arrive before it is answered 408 ``request_timeout``."""
    processing_timeout_seconds: float = Field(default=60.0, ge=5.0, le=300.0)
    """How long decoding or recognition of one upload may run before the request is answered 503
    ``processing_timeout``; the processing slot stays taken until the computation ends."""
    allowed_mime_types: tuple[str, ...] = ("image/jpeg", "image/png", "image/webp")
    evidence_thumbnails: bool = True
    """Serve reduced copies of gallery photographs as evidence (``/v1/evidence/images/{id}``): only
    photographs whose license and attribution passed validation, always shown with both. When off,
    evidence is listed with its source link and attribution only."""
    # Partner portal (tourism product T5, D-044; D-Q34 and D-Q42 OPEN). Off unless every part is set.
    portal_identity: str = "off"
    """``off`` (default: every portal route answers 404) or ``fake``: the deterministic development
    identity of synthetic users (``domain/dev_tokens.py``). There is no production identity."""
    portal_dev_secret: SecretStr | None = None
    """The HMAC secret of development tokens, at least 32 bytes; required with ``fake``. Never logged."""
    portal_store_path: Path | None = None
    """The portal's SQLite file; required with ``fake``. Outside the repository or under a git-ignored
    binary directory, like the image store."""
    portal_token_max_minutes: int = Field(default=60, ge=1, le=480)
    """The longest lifetime a development token may have; a longer one is refused."""
    portal_requests_per_minute: int = Field(default=120, ge=1, le=6000)
    """Portal requests per authenticated user and minute (per-client limit, D-Q34); then 429."""
    portal_writes_per_minute: int = Field(default=30, ge=1, le=600)
    """Of those, the changes (POST, PUT, PATCH, DELETE) per authenticated user and minute."""
    # Guest guides (tourism product T6, D-045; D-Q45 OPEN): served only while the portal is on.
    guest_retention_days: int = Field(default=90, ge=2, le=366)
    """How many days of guest figures are kept (today included); older ones are deleted. A provisional
    development value: D-Q45 fixes the retention limit after a legal review."""
    guest_events_per_minute: int = Field(default=60, ge=1, le=6000)
    """Counted guest events per guide and minute, and ten times as many for all guides of one organisation
    (never shared between organisations); beyond them, events are not counted and the answer is the same."""
    # Deployment profile (tourism product T7, D-046 Proposed; D-Q7, D-Q34, D-Q44 OPEN). The rules of each
    # profile are checked by every command before it runs (``interfaces.composition.check_settings``).
    environment: str = "development"
    """``development`` (default), ``test``, ``staging`` (a loopback-only simulation under the production
    rules) or ``production`` (behind a TLS proxy on the same host; the service still listens on loopback)."""
    public_host: str | None = None
    """Production only: the one DNS name the TLS proxy serves (for example ``guide.example.org``). Added to
    the names the host guard accepts; never an IP address, a port or a local name."""

    @field_validator("allowed_mime_types")
    @classmethod
    def _image_types_listed_once(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        """At least one type, each once. Whether the decoder can read each is checked against the domain's
        registry by every command (``interfaces.composition.check_settings``): this layer imports nothing."""
        if not value or len(set(value)) != len(value):
            raise ValueError("must be a non-empty list of distinct image types")
        return value

    @field_validator("persist_user_images")
    @classmethod
    def _uploads_are_never_stored(cls, value: bool) -> bool:
        """No code stores an upload (NFR-5): accepting ``true`` would let an operator believe otherwise."""
        if value:
            raise ValueError("storing uploads is not implemented; uploads are never stored")
        return value

    @field_validator("portal_identity")
    @classmethod
    def _known_portal_identity(cls, value: str) -> str:
        if value not in PORTAL_IDENTITIES:
            raise ValueError(f"portal_identity must be one of {sorted(PORTAL_IDENTITIES)}")
        return value

    @model_validator(mode="after")
    def _portal_needs_every_part(self) -> Settings:
        """No insecure fallback: the development identity runs only with its secret and its store."""
        if self.portal_identity == "fake":
            secret = self.portal_dev_secret.get_secret_value() if self.portal_dev_secret else ""
            if len(secret.encode("utf-8")) < PORTAL_MIN_SECRET_BYTES:
                raise ValueError(f"portal_dev_secret must be set to at least {PORTAL_MIN_SECRET_BYTES} bytes")
            if self.portal_store_path is None:
                raise ValueError("portal_store_path must be set with portal_identity=fake")
        return self

    @field_validator("environment")
    @classmethod
    def _known_environment(cls, value: str) -> str:
        if value not in ENVIRONMENTS:
            raise ValueError(f"environment must be one of {sorted(ENVIRONMENTS)}")
        return value

    @field_validator("public_host")
    @classmethod
    def _public_host_is_given_as_is(cls, value: str | None) -> str | None:
        """Structure only (the rules are the domain's, ``domain/deployment.py``): no empty value, no
        surrounding space or upper case quietly corrected into another name."""
        if value is not None and (not value or value != value.strip().lower()):
            raise ValueError("public_host must be a lower-case name without spaces")
        return value

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in _LOG_LEVELS:
            raise ValueError(f"log_level must be one of {sorted(_LOG_LEVELS)}")
        return level

    @model_validator(mode="after")
    def _binaries_never_under_tracked_paths(self) -> Settings:
        """Binary directories must be outside the repository or one of its git-ignored binary directories."""
        for name in ("image_store_dir", "artifacts_dir", "portal_store_path"):
            if getattr(self, name) is None:
                continue
            path = Path(getattr(self, name)).resolve()
            inside = path.is_relative_to(REPOSITORY_ROOT)
            ignored = any(path == allowed or path.is_relative_to(allowed) for allowed in IGNORED_BINARY_DIRS)
            if inside and not ignored:
                raise ValueError(
                    f"{name} must be outside the repository or under a git-ignored binary directory "
                    f"({', '.join(str(p.relative_to(REPOSITORY_ROOT)) for p in IGNORED_BINARY_DIRS)}); D-008"
                )
        return self

    @model_validator(mode="after")
    def _reject_unknown_prefixed_variables(self) -> Settings:
        """pydantic-settings ignores unrecognised ``EYE_OF_RA_*`` variables; a typo must not pass silently.
        The documented test-gate variables are not settings and are exempt."""
        known = {f"{ENV_PREFIX}{name}".upper() for name in type(self).model_fields} | TEST_GATE_VARIABLES
        unknown = sorted(
            key for key in os.environ if key.upper().startswith(ENV_PREFIX) and key.upper() not in known
        )
        if unknown:
            raise ValueError(f"unknown configuration variable(s): {', '.join(unknown)}")
        return self
