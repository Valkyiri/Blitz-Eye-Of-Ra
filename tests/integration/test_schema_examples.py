"""Regression: the examples documented inside data/manifest.schema.json behave as documented."""

from __future__ import annotations

import pytest

from eye_of_ra.adapters.schema_checker import JsonSchemaChecker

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


def test_violation_messages_name_the_offending_path(schema_check: JsonSchemaChecker) -> None:
    record = dict(schema_check.schema["examples"][1])
    record["split"] = "nowhere"
    messages = schema_check(record)
    assert any(message.startswith("split:") for message in messages)
