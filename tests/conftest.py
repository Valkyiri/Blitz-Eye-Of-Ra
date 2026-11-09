"""Shared fixtures. Real repository data files are read; every manifest record used in tests is SYNTHETIC."""

from __future__ import annotations

from pathlib import Path

import pytest

from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.schema_checker import JsonSchemaChecker
from eye_of_ra.domain.taxonomy import LandmarkRegistry

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = REPO_ROOT / "data" / "landmarks.json"
SCHEMA_PATH = REPO_ROOT / "data" / "manifest.schema.json"


@pytest.fixture(scope="session")
def registry() -> LandmarkRegistry:
    return load_registry(REGISTRY_PATH)


@pytest.fixture(scope="session")
def schema_check() -> JsonSchemaChecker:
    return JsonSchemaChecker(SCHEMA_PATH)
