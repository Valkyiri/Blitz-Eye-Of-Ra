"""Schema layer of manifest validation: JSON Schema Draft 2020-12 with format checking.

Format assertions fail closed: every ``format`` the schema uses must have a registered checker, otherwise the
checker refuses to start. Without this, an environment missing an optional format library would silently
accept values (for example non-ASCII ``source_url`` strings) that another environment rejects.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError, ValidationError

_NON_SCHEMA_KEYS = frozenset({"examples", "x-invalid-examples", "x-registry-validation"})


class SchemaLoadError(ValueError):
    """The schema file is missing, unreadable, not a valid Draft 2020-12 schema, or uses a format that cannot
    be checked in this environment."""


class JsonSchemaChecker:
    """Callable returning human-readable violation messages for one record (empty list when valid)."""

    def __init__(self, schema_path: Path, format_checker: FormatChecker | None = None) -> None:
        try:
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SchemaLoadError(f"cannot load schema {schema_path}: {exc}") from exc
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as exc:
            raise SchemaLoadError(f"schema {schema_path} is invalid: {exc.message}") from exc
        checker = format_checker if format_checker is not None else FormatChecker()
        missing = sorted(formats_used(schema) - set(checker.checkers))
        if missing:
            raise SchemaLoadError(
                f"schema {schema_path} uses format(s) {missing} with no registered checker; "
                "install the format dependency (rfc3986-validator) so validation fails closed"
            )
        self.schema: dict[str, Any] = schema
        self._validator = Draft202012Validator(schema, format_checker=checker)

    def __call__(self, record: Mapping[str, Any]) -> list[str]:
        errors = sorted(self._validator.iter_errors(record), key=_error_sort_key)
        return [_format(error) for error in errors]


def formats_used(node: Any) -> set[str]:
    """Every ``format`` value declared in the schema body (documentation examples are skipped)."""
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _NON_SCHEMA_KEYS:
                continue
            if key == "format" and isinstance(value, str):
                found.add(value)
            else:
                found |= formats_used(value)
    elif isinstance(node, list):
        for item in node:
            found |= formats_used(item)
    return found


def _error_sort_key(error: ValidationError) -> str:
    return "/".join(str(part) for part in error.absolute_path)


def _format(error: ValidationError) -> str:
    path = _error_sort_key(error) or "<record>"
    return f"{path}: {error.message}"
