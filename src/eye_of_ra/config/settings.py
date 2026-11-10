"""Typed runtime settings (ARCHITECTURE.md §6). Environment variables use the ``EYE_OF_RA_`` prefix.

Defaults are the secure choice: user images are never persisted, EXIF is stripped, input sizes are bounded,
and binaries live in git-ignored directories (``data/store``, ``artifacts``) or outside the repository.
Unknown ``EYE_OF_RA_*`` variables are rejected to surface typos.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT: Final = Path(__file__).resolve().parents[3]
ENV_PREFIX: Final = "EYE_OF_RA_"
# Variables that gate optional test runs (README); the tests read them, Settings never does.
TEST_GATE_VARIABLES: Final = frozenset({f"{ENV_PREFIX}RUN_MODEL_TESTS"})
IGNORED_BINARY_DIRS: Final = (REPOSITORY_ROOT / "data" / "store", REPOSITORY_ROOT / "artifacts")
_LOG_LEVELS: Final = frozenset({"DEBUG", "INFO", "WARNING", "ERROR"})
_DEFAULT_MAX_IMAGE_BYTES: Final = 20 * 1024 * 1024
_DEFAULT_MAX_IMAGE_PIXELS: Final = 24_000_000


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
    text_retriever: str = "hybrid"
    max_question_chars: int = Field(default=500, gt=0)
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
    encoder_image_size: int = Field(default=224, gt=0)
    commons_user_agent: str = (
        "BlitzEyeOfRa/0.4 (independent research project; https://github.com/Valkyiri/Blitz-Eye-Of-Ra)"
    )
    log_level: str = "INFO"
    persist_user_images: bool = False
    strip_exif: bool = True
    max_image_bytes: int = Field(default=_DEFAULT_MAX_IMAGE_BYTES, gt=0)
    max_image_pixels: int = Field(default=_DEFAULT_MAX_IMAGE_PIXELS, gt=0)
    """Uploads above this are refused before any pixel is decoded. 24 megapixels admits the photographs
    of current phones (12 and 24 megapixels) and most cameras; a 24-megapixel decode needs about 100 MB
    for JPEG and PNG and about 470 MB for WebP (reports/milestone_10_api_demo.md)."""
    max_decoded_side: int = Field(default=3072, ge=224)
    """An upload whose longer side exceeds this is reduced to fit before recognition. Every stored image
    of the gallery, calibration and validation splits is smaller (2916 pixels at most), so recognition
    of the evaluated images is unchanged; the encoder itself works at 224 pixels."""
    max_concurrent_inference: int = Field(default=2, ge=1, le=32)
    """How many uploads are decoded or recognised at the same time; further requests wait."""
    allowed_mime_types: tuple[str, ...] = ("image/jpeg", "image/png", "image/webp")
    evidence_thumbnails: bool = True
    """Serve reduced copies of gallery photographs as evidence (``/v1/evidence/images/{id}``): only
    photographs whose license and attribution passed validation, always shown with both. When off,
    evidence is listed with its source link and attribution only."""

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
        for name in ("image_store_dir", "artifacts_dir"):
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
