"""Schema layer of manifest validation: JSON Schema Draft 2020-12 with format checking."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError, ValidationError


class SchemaLoadError(ValueError):
    """The schema file is missing, unreadable, or not a valid Draft 2020-12 schema."""


class JsonSchemaChecker:
    """Callable returning human-readable violation messages for one record (empty list when valid)."""

    def __init__(self, schema_path: Path) -> None:
        try:
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SchemaLoadError(f"cannot load schema {schema_path}: {exc}") from exc
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as exc:
            raise SchemaLoadError(f"schema {schema_path} is invalid: {exc.message}") from exc
        self.schema: dict[str, Any] = schema
        self._validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def __call__(self, record: Mapping[str, Any]) -> list[str]:
        errors = sorted(self._validator.iter_errors(record), key=_error_sort_key)
        return [_format(error) for error in errors]


def _error_sort_key(error: ValidationError) -> str:
    return "/".join(str(part) for part in error.absolute_path)


def _format(error: ValidationError) -> str:
    path = _error_sort_key(error) or "<record>"
    return f"{path}: {error.message}"
