"""Static checks of the reproduction-environment container definition (Milestone 12, D-039). These read the
Dockerfile and .dockerignore as text; nothing is built or run, and passing them says nothing about whether
the image builds or works (the build needs authorised downloads, D-Q37)."""

from __future__ import annotations

import re

from eye_of_ra.config.settings import REPOSITORY_ROOT

DOCKERFILE = (REPOSITORY_ROOT / "Dockerfile").read_text(encoding="utf-8")
IGNORE = (REPOSITORY_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
INSTRUCTIONS = [
    line.strip() for line in DOCKERFILE.splitlines() if line.strip() and not line.lstrip().startswith("#")
]


def test_every_base_image_comes_from_an_argument_without_a_default_and_must_be_a_digest() -> None:
    images = [line.split()[1] for line in INSTRUCTIONS if line.startswith("FROM ")]
    assert images == ["${UV_IMAGE}", "${PYTHON_IMAGE}"]
    declared = [line for line in INSTRUCTIONS if line.startswith("ARG ")]
    assert "ARG PYTHON_IMAGE" in declared and "ARG UV_IMAGE" in declared
    assert not any("=" in line for line in declared if "IMAGE" in line), "no default image tag"
    assert DOCKERFILE.count("*@sha256:*)") == 2 and "exit 1" in DOCKERFILE


def test_the_container_serves_nothing_and_runs_as_an_unprivileged_user() -> None:
    assert not any(line.startswith("EXPOSE") for line in INSTRUCTIONS)
    assert "serve" not in next(line for line in INSTRUCTIONS if line.startswith("CMD"))
    users = [line for line in INSTRUCTIONS if line.startswith("USER ")]
    assert users == ["USER eyeofra"]
    assert INSTRUCTIONS.index(users[0]) < min(i for i, line in enumerate(INSTRUCTIONS) if "uv sync" in line)


def test_dependencies_come_from_the_lock_file_unchanged_and_nothing_is_fetched_by_url() -> None:
    syncs = [line for line in INSTRUCTIONS if "uv sync" in line]
    assert syncs and all("--locked" in line for line in syncs)
    assert not re.search(r"--(extra-)?index-url|--index\b|pip install|curl |wget |ADD http", DOCKERFILE)
    assert "HF_HUB_OFFLINE=1" in DOCKERFILE and "UV_PYTHON_DOWNLOADS=never" in DOCKERFILE


def test_no_secret_is_set_and_no_asset_or_local_file_enters_the_build_context() -> None:
    assert not re.search(r"(?i)(token|password|secret|api_key)\s*=", DOCKERFILE)
    for excluded in (
        ".git",
        "**/.venv",
        "**/.env",
        "data/store",
        "artifacts",
        "**/weights",
        "**/models",
        "tone 4*",
    ):
        assert excluded in IGNORE, excluded


def test_every_binary_pattern_of_gitignore_is_excluded_at_any_depth() -> None:
    """Docker's patterns do not cross "/": a pattern must start with "**/" to match below the root (review of
    Milestone 12). Every file pattern .gitignore keeps out of git is kept out of the image."""
    gitignore = (REPOSITORY_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    patterns = [line.strip().rstrip("/") for line in gitignore if line.strip().startswith("*.")]
    assert {"*.safetensors", "*.npy", "*.jpg", "*.pt", "*.onnx"} <= set(patterns)
    for pattern in patterns:
        assert f"**/{pattern}" in IGNORE, pattern


def test_the_default_command_runs_the_checks_of_ci() -> None:
    command = next(line for line in INSTRUCTIONS if line.startswith("CMD"))
    for check in (
        "ruff check",
        "ruff format --check",
        "mypy",
        "lint-imports",
        "pytest --cov",
        "openapi --check",
    ):
        assert check in command, check
