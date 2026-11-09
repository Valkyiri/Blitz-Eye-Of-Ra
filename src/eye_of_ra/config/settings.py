"""Typed runtime settings (ARCHITECTURE.md §6). Environment variables use the ``EYE_OF_RA_`` prefix.

Defaults are the secure choice: user images are never persisted, EXIF is stripped, input sizes are bounded,
and the image store must live outside the repository. Unknown ``EYE_OF_RA_*`` variables are rejected to
surface typos.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT: Final = Path(__file__).resolve().parents[3]
ENV_PREFIX: Final = "EYE_OF_RA_"
_LOG_LEVELS: Final = frozenset({"DEBUG", "INFO", "WARNING", "ERROR"})
_DEFAULT_MAX_IMAGE_BYTES: Final = 20 * 1024 * 1024
_DEFAULT_MAX_IMAGE_PIXELS: Final = 50_000_000


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX, env_file=".env", env_file_encoding="utf-8", extra="forbid", frozen=True
    )

    registry_path: Path = Path("data/landmarks.json")
    manifest_schema_path: Path = Path("data/manifest.schema.json")
    image_store_dir: Path | None = None
    log_level: str = "INFO"
    persist_user_images: bool = False
    strip_exif: bool = True
    max_image_bytes: int = Field(default=_DEFAULT_MAX_IMAGE_BYTES, gt=0)
    max_image_pixels: int = Field(default=_DEFAULT_MAX_IMAGE_PIXELS, gt=0)
    allowed_mime_types: tuple[str, ...] = ("image/jpeg", "image/png", "image/webp")

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in _LOG_LEVELS:
            raise ValueError(f"log_level must be one of {sorted(_LOG_LEVELS)}")
        return level

    @model_validator(mode="after")
    def _image_store_outside_repository(self) -> Settings:
        store = self.image_store_dir
        if store is not None and store.resolve().is_relative_to(REPOSITORY_ROOT):
            raise ValueError(
                "image_store_dir must be outside the repository (datasets are never committed, D-008)"
            )
        return self

    @model_validator(mode="after")
    def _reject_unknown_prefixed_variables(self) -> Settings:
        """pydantic-settings ignores unrecognised ``EYE_OF_RA_*`` variables; a typo must not pass silently."""
        known = {f"{ENV_PREFIX}{name}".upper() for name in type(self).model_fields}
        unknown = sorted(
            key for key in os.environ if key.upper().startswith(ENV_PREFIX) and key.upper() not in known
        )
        if unknown:
            raise ValueError(f"unknown configuration variable(s): {', '.join(unknown)}")
        return self
