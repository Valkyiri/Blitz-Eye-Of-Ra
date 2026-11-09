"""Regression: the examples documented inside data/manifest.schema.json behave as documented."""

from __future__ import annotations

import json

import pytest
from jsonschema import FormatChecker

from eye_of_ra.adapters.schema_checker import JsonSchemaChecker, SchemaLoadError, formats_used
from tests.conftest import SCHEMA_PATH

pytestmark = pytest.mark.integration


def test_documented_valid_examples_pass_the_schema(schema_check: JsonSchemaChecker) -> None:
    examples = schema_check.schema["examples"]
    assert len(examples) >= 4
    for example in examples:
        assert schema_check(example) == [], example.get("record_stage")


def test_documented_invalid_examples_fail_the_schema(schema_check: JsonSchemaChecker) -> None:
    invalid = schema_check.schema["x-invalid-examples"]
    assert len(invalid) >= 11
    for item in invalid:
        assert schema_check(item["record"]), item["why"]


def test_non_ascii_source_url_is_rejected_by_the_uri_format(schema_check: JsonSchemaChecker) -> None:
    record = dict(schema_check.schema["examples"][0])
    record["source_url"] = "https://commons.wikimedia.org/wiki/File:أبو_الهول.jpg"
    assert any(message.startswith("source_url:") for message in schema_check(record))
    record["source_url"] = (
        "https://commons.wikimedia.org/wiki/File:%D8%A3%D8%A8%D9%88_%D8%A7%D9%84%D9%87%D9%88%D9%84.jpg"
    )
    assert schema_check(record) == []


def test_checker_refuses_to_start_without_a_checker_for_every_schema_format() -> None:
    assert formats_used(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))) == {"date", "uri"}
    with pytest.raises(SchemaLoadError, match="uri"):
        JsonSchemaChecker(SCHEMA_PATH, format_checker=FormatChecker(formats=["date"]))


def test_violation_messages_name_the_offending_path(schema_check: JsonSchemaChecker) -> None:
    record = dict(schema_check.schema["examples"][1])
    record["split"] = "nowhere"
    messages = schema_check(record)
    assert any(message.startswith("split:") for message in messages)
