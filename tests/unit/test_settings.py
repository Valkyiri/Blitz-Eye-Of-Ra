"""Secure configuration defaults and environment overrides."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from eye_of_ra.config.settings import REPOSITORY_ROOT, Settings


def test_defaults_are_the_secure_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EYE_OF_RA_PERSIST_USER_IMAGES", raising=False)
    settings = Settings(_env_file=None)
    assert settings.persist_user_images is False
    assert settings.strip_exif is True
    assert settings.image_store_dir == REPOSITORY_ROOT / "data" / "store"
    assert settings.artifacts_dir == REPOSITORY_ROOT / "artifacts"
    assert settings.max_image_bytes > 0
    assert settings.registry_path == Path("data/landmarks.json")


def test_environment_overrides_are_applied_and_normalised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EYE_OF_RA_LOG_LEVEL", " debug ")
    monkeypatch.setenv("EYE_OF_RA_MAX_IMAGE_BYTES", "1024")
    settings = Settings(_env_file=None)
    assert settings.log_level == "DEBUG"
    assert settings.max_image_bytes == 1024


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EYE_OF_RA_LOG_LEVEL", "LOUD")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_image_store_under_tracked_repository_path_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EYE_OF_RA_IMAGE_STORE_DIR", str(REPOSITORY_ROOT / "data" / "manifests" / "store"))
    with pytest.raises(ValidationError, match="git-ignored binary directory"):
        Settings(_env_file=None)


def test_artifacts_under_tracked_repository_path_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EYE_OF_RA_ARTIFACTS_DIR", str(REPOSITORY_ROOT / "src" / "artifacts"))
    with pytest.raises(ValidationError, match="git-ignored binary directory"):
        Settings(_env_file=None)


def test_git_ignored_binary_directories_are_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EYE_OF_RA_IMAGE_STORE_DIR", str(REPOSITORY_ROOT / "data" / "store" / "slice"))
    monkeypatch.setenv("EYE_OF_RA_ARTIFACTS_DIR", str(REPOSITORY_ROOT / "artifacts" / "x"))
    settings = Settings(_env_file=None)
    assert settings.image_store_dir == REPOSITORY_ROOT / "data" / "store" / "slice"


def test_image_store_outside_repository_is_accepted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EYE_OF_RA_IMAGE_STORE_DIR", str(tmp_path))
    assert Settings(_env_file=None).image_store_dir == tmp_path


def test_unknown_prefixed_variables_are_rejected_to_catch_typos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EYE_OF_RA_PERSIST_USER_IMAGE", "true")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_the_model_test_gate_variable_is_not_an_unknown_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EYE_OF_RA_RUN_MODEL_TESTS", "1")
    assert Settings(_env_file=None).encoder_image_size == 224
