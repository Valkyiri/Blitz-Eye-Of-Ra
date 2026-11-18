"""The committed OpenAPI document is the application's own (Milestone 10).

``contracts/openapi-v1.json`` is written by ``eye-of-ra openapi`` from the running application. These tests
fail when the two drift apart, when a response the application actually sends does not validate against the
committed schemas, or when a Milestone 7 field leaves the document. The service is SYNTHETIC (no model).
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from PIL import Image

from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import cli_api
from eye_of_ra.interfaces.api import API_CONTRACT_VERSION, OPENAPI_PATH, RESEARCH_NOTICE
from eye_of_ra.interfaces.cli import main
from tests import fakes
from tests.api_world import ApiWorld, build_world, image_part
from tests.conftest import REPO_ROOT
from tests.integration.test_api_contract import M7_CONTRACT

pytestmark = pytest.mark.integration
CONTRACT_FILE = REPO_ROOT / cli_api.CONTRACT_PATH
SPHINX = "lm_great_sphinx"
EXPECTED_OPERATIONS = {
    ("get", "/v1/health"),
    ("get", "/v1/version"),
    ("get", "/v1/limits"),
    ("get", "/v1/metrics"),  # contract 1.1.0 (Milestone 11)
    ("get", "/v1/landmarks"),
    ("get", "/v1/landmarks/{landmark_id}"),
    ("get", "/v1/evidence/images/{image_id}"),
    ("post", "/v1/identify"),
    ("post", "/v1/ask"),
    # contract 1.4.0 (tourism product T5): the partner portal, development identity only
    ("get", "/v1/portal/me"),
    ("get", "/v1/portal/organisations/{tenant_id}"),
    ("patch", "/v1/portal/organisations/{tenant_id}/profile"),
    ("get", "/v1/portal/organisations/{tenant_id}/members"),
    ("put", "/v1/portal/organisations/{tenant_id}/members/{user_id}"),
    ("delete", "/v1/portal/organisations/{tenant_id}/members/{user_id}"),
    ("get", "/v1/portal/organisations/{tenant_id}/itineraries"),
    ("post", "/v1/portal/organisations/{tenant_id}/itineraries"),
    ("get", "/v1/portal/organisations/{tenant_id}/itineraries/{itinerary_id}"),
    ("put", "/v1/portal/organisations/{tenant_id}/itineraries/{itinerary_id}"),
    ("delete", "/v1/portal/organisations/{tenant_id}/itineraries/{itinerary_id}"),
    ("get", "/v1/portal/organisations/{tenant_id}/links"),
    ("post", "/v1/portal/organisations/{tenant_id}/links"),
    ("put", "/v1/portal/organisations/{tenant_id}/links/{link_id}"),
    ("delete", "/v1/portal/organisations/{tenant_id}/links/{link_id}"),
    ("get", "/v1/portal/organisations/{tenant_id}/audit"),
    ("get", "/v1/portal/operator/organisations"),
    ("post", "/v1/portal/operator/organisations"),
    ("put", "/v1/portal/operator/organisations/{tenant_id}/members/{user_id}"),
    ("put", "/v1/portal/operator/organisations/{tenant_id}/status"),
    # contract 1.5.0 (tourism product T6): guest guides on the local preview, their QR codes and figures
    ("get", "/v1/portal/organisations/{tenant_id}/guides"),
    ("put", "/v1/portal/organisations/{tenant_id}/links/{link_id}/guide"),
    ("get", "/v1/portal/organisations/{tenant_id}/links/{link_id}/qr"),
    ("get", "/v1/portal/organisations/{tenant_id}/analytics"),
    ("get", "/v1/guest/guides/{code}"),
    ("post", "/v1/guest/guides/{code}/events"),
    # contract 1.6.0 (tourism product T7): readiness, for the operator on this machine
    ("get", "/v1/ready"),
}
_JSON_TYPES = {"str": "string", "float": "number", "int": "integer", "bool": "boolean"}


@pytest.fixture(scope="module")
def committed() -> dict[str, Any]:
    return dict(json.loads(CONTRACT_FILE.read_text(encoding="utf-8")))


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> ApiWorld:
    return build_world(tmp_path, registry)


def _validator(document: dict[str, Any], schema: dict[str, Any]) -> Draft202012Validator:
    """A validator for one schema of the document, with the document's components in reach of ``$ref``."""
    return Draft202012Validator({**schema, "components": document["components"]})


def _response_schema(document: dict[str, Any], method: str, path: str, status: int) -> dict[str, Any]:
    response = document["paths"][path][method]["responses"][str(status)]
    return dict(response["content"]["application/json"]["schema"])


def _check(document: dict[str, Any], method: str, path: str, response: Any) -> None:
    schema = _response_schema(document, method, path, response.status_code)
    errors = sorted(_validator(document, schema).iter_errors(response.json()), key=str)
    assert not errors, f"{method.upper()} {path} {response.status_code}: {errors[0].message}"


# ----- the file is the application's document ------------------------------------------------------------


def test_the_committed_document_is_what_the_application_generates(committed: dict[str, Any]) -> None:
    current = cli_api.openapi_document(Settings(_env_file=None))
    assert cli_api.contract_differences(committed, current) == []
    assert committed == current
    # byte for byte, so that a regeneration never produces a diff on an unchanged application
    assert CONTRACT_FILE.read_bytes() == cli_api.render_openapi(current).encode("utf-8")


def test_the_served_document_is_the_committed_one(world: ApiWorld, committed: dict[str, Any]) -> None:
    served = world.client.get(OPENAPI_PATH)
    assert served.status_code == 200 and served.json() == committed


def test_the_document_does_not_depend_on_local_settings(committed: dict[str, Any], tmp_path: Path) -> None:
    other = Settings(
        _env_file=None,
        max_image_bytes=123_456,
        max_question_chars=77,
        evidence_thumbnails=False,
        image_store_dir=tmp_path,
    )
    assert cli_api.openapi_document(other) == committed


def test_the_document_is_versioned_and_states_what_the_service_is(committed: dict[str, Any]) -> None:
    info = committed["info"]
    assert info["version"] == API_CONTRACT_VERSION == "1.6.0" and committed["openapi"].startswith("3.1")
    assert RESEARCH_NOTICE in info["description"]
    assert RESEARCH_NOTICE == (
        "This is a research demonstration. Recognition is limited to supported landmarks, and "
        "unknown-landmark detection remains under validation."
    )
    assert "no statement is human-verified" in " ".join(info["description"].split())


def test_the_command_writes_checks_and_reports_drift(
    tmp_path: Path, committed: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "contract" / "openapi.json"
    assert main(["openapi", "--out", str(target)]) == cli_api.EXIT_OK
    assert target.read_bytes() == CONTRACT_FILE.read_bytes() and b"\r\n" not in target.read_bytes()
    assert main(["openapi", "--check", "--out", str(target)]) == cli_api.EXIT_OK
    assert "CURRENT" in capsys.readouterr().out
    assert main(["openapi", "--check", "--out", str(CONTRACT_FILE)]) == cli_api.EXIT_OK

    drifted = json.loads(target.read_text(encoding="utf-8"))
    del drifted["paths"]["/v1/landmarks"]
    drifted["paths"]["/v1/ghost"] = {"get": {}}
    drifted["components"]["schemas"]["AnswerOut"]["properties"].pop("claims")
    drifted["info"]["version"] = "0.0.1"
    target.write_text(json.dumps(drifted), encoding="utf-8")
    capsys.readouterr()
    assert main(["openapi", "--check", "--out", str(target)]) == cli_api.EXIT_FAILED
    output = capsys.readouterr().out
    assert "STALE" in output and "path /v1/landmarks: in the application, not in the file" in output
    assert "path /v1/ghost: in the file, not in the application" in output
    assert "schema AnswerOut: differs" in output and "info differs" in output
    assert main(["openapi", "--check", "--out", str(tmp_path / "absent.json")]) == cli_api.EXIT_USAGE


# ----- what the document promises ------------------------------------------------------------------------


def test_exactly_the_v1_operations_are_documented(committed: dict[str, Any]) -> None:
    operations = {(method, path) for path, item in committed["paths"].items() for method in item}
    assert operations == EXPECTED_OPERATIONS
    assert all(path.startswith("/v1/") for path in committed["paths"])  # the page is not part of the API


def test_every_error_response_is_the_error_contract(committed: dict[str, Any]) -> None:
    documented: dict[tuple[str, str], set[int]] = {}
    for path, item in committed["paths"].items():
        for method, operation in item.items():
            for status, response in operation["responses"].items():
                if int(status) < 400:
                    continue
                schema = response["content"]["application/json"]["schema"]
                assert schema == {"$ref": "#/components/schemas/ErrorResponse"}, (method, path, status)
                assert "`" in response["description"]  # names the error code(s)
                documented.setdefault((method, path), set()).add(int(status))
    for upload in (("post", "/v1/identify"), ("post", "/v1/ask")):
        assert documented[upload] == {400, 408, 413, 415, 422, 500, 503}
    assert documented[("get", "/v1/landmarks/{landmark_id}")] == {404, 422, 500, 503}
    assert documented[("get", "/v1/evidence/images/{image_id}")] == {404, 422, 500, 503}
    assert documented[("get", "/v1/landmarks")] == documented[("get", "/v1/version")] == {500, 503}
    # an operation that needs no pipeline documents the internal error only
    assert documented[("get", "/v1/health")] == documented[("get", "/v1/limits")] == {500}
    # each operation names the codes it can send, and only those
    identify, ask = (committed["paths"][path]["post"]["responses"] for path in ("/v1/identify", "/v1/ask"))
    assert "invalid_question" in ask["422"]["description"]
    assert "invalid_question" not in identify["422"]["description"]  # identify takes no question
    for responses in (identify, ask):
        assert "`invalid_image`" in responses["400"]["description"]
        assert "`malformed_request`" in responses["400"]["description"]
        assert "`request_too_large`" in responses["413"]["description"]
        assert "`internal_error`" in responses["500"]["description"]
    # what any address can answer is stated once, in the description of the API
    for code in ("not_found", "method_not_allowed", "request_too_large"):
        assert f"`{code}`" in committed["info"]["description"]
    assert "HTTPValidationError" not in committed["components"]["schemas"]
    error = committed["components"]["schemas"]["ErrorResponse"]
    assert set(error["required"]) == {"code", "detail", "request_id"} and "errors" in error["properties"]


def test_the_upload_and_the_parameters_are_described(committed: dict[str, Any]) -> None:
    for path, name in (
        ("/v1/identify", "Body_identify_v1_identify_post"),
        ("/v1/ask", "Body_ask_v1_ask_post"),
    ):
        body = committed["paths"][path]["post"]["requestBody"]
        assert body["required"] is True and list(body["content"]) == ["multipart/form-data"]
        schema = committed["components"]["schemas"][name]
        assert schema["required"] == ["image"] and schema["properties"]["image"]["type"] == "string"
        assert "/v1/limits" in schema["properties"]["image"]["description"]
    assert "question" in committed["components"]["schemas"]["Body_ask_v1_ask_post"]["properties"]
    assert (
        "question" not in committed["components"]["schemas"]["Body_identify_v1_identify_post"]["properties"]
    )
    (landmark_id,) = committed["paths"]["/v1/landmarks/{landmark_id}"]["get"]["parameters"]
    assert landmark_id["in"] == "path" and landmark_id["schema"]["pattern"] == "^lm_[a-z0-9_]{1,80}$"
    (image_id,) = committed["paths"]["/v1/evidence/images/{image_id}"]["get"]["parameters"]
    assert image_id["schema"]["pattern"] == "^img_[0-9a-f]{16}$"
    thumbnail = committed["paths"]["/v1/evidence/images/{image_id}"]["get"]["responses"]["200"]
    assert list(thumbnail["content"]) == ["image/jpeg"]


def test_scores_are_documented_as_scores_not_probabilities(committed: dict[str, Any]) -> None:
    schemas = committed["components"]["schemas"]
    for model, field in (
        ("HypothesisOut", "score"),
        ("HypothesisOut", "confidence"),
        ("DecisionOut", "confidence"),
    ):
        description = schemas[model]["properties"][field]["description"].lower()
        assert "not a probability" in description or "not a calibrated probability" in description
    assert "diagnostics" in schemas["DecisionOut"]["properties"]["hypotheses"]["description"]
    assert "none of them establishes that a statement is true" in " ".join(
        schemas["ClaimVerificationOut"]["description"].split()
    )
    assert "attribution" in schemas["ImageEvidenceOut"]["properties"]["thumbnail_url"]["description"]


def test_every_milestone_7_field_is_still_in_the_document(committed: dict[str, Any]) -> None:
    schemas = committed["components"]["schemas"]
    for model, fields in M7_CONTRACT.items():
        assert model in schemas, f"{model} left the contract"
        properties, required = schemas[model]["properties"], set(schemas[model].get("required", []))
        for field, (kind, is_required) in fields.items():
            assert field in properties, f"{model}.{field} left the contract"
            assert (field in required) is is_required, f"{model}.{field} changed its requiredness"
            expected = _JSON_TYPES.get(kind)
            if expected is not None:
                assert properties[field]["type"] == expected, f"{model}.{field} changed its type"


# ----- what the application sends validates against the committed schemas --------------------------------


def test_successful_responses_validate_against_the_committed_schemas(
    world: ApiWorld, committed: dict[str, Any]
) -> None:
    client = world.client
    known, unknown = image_part(fakes.landmark_jpeg(SPHINX, 41)), image_part(fakes.distractor_jpeg(2))
    for path in ("/v1/health", "/v1/version", "/v1/limits", "/v1/landmarks"):
        _check(committed, "get", path, client.get(path))
    detail = client.get(f"/v1/landmarks/{SPHINX}")
    assert detail.status_code == 200
    _check(committed, "get", "/v1/landmarks/{landmark_id}", detail)
    for files in (known, unknown):
        identify = client.post("/v1/identify", files=files)
        assert identify.status_code == 200
        _check(committed, "post", "/v1/identify", identify)
        for question in (None, "When was it built?", "Who painted the ceiling?"):
            ask = client.post("/v1/ask", files=files, data={"question": question} if question else {})
            assert ask.status_code == 200
            _check(committed, "post", "/v1/ask", ask)
    # the validator is not vacuous: a response with a field removed or retyped is rejected
    broken = client.post("/v1/ask", files=known).json()
    del broken["answer"]["citations"]
    schema = _response_schema(committed, "post", "/v1/ask", 200)
    assert list(_validator(committed, schema).iter_errors(broken))
    retyped = client.post("/v1/identify", files=known).json()
    retyped["decision"]["hypotheses"][0]["score"] = "high"
    schema = _response_schema(committed, "post", "/v1/identify", 200)
    assert list(_validator(committed, schema).iter_errors(retyped))


def test_error_responses_validate_against_the_committed_schemas(
    world: ApiWorld, committed: dict[str, Any], registry: LandmarkRegistry, tmp_path: Path
) -> None:
    client = world.client
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(buffer, format="GIF")
    cases = [
        ("post", "/v1/identify", client.post("/v1/identify", files=image_part(b"not an image")), 400),
        ("post", "/v1/ask", client.post("/v1/ask", files=image_part(b"\x00" * 600_000)), 413),
        ("post", "/v1/identify", client.post("/v1/identify", files=image_part(buffer.getvalue())), 415),
        ("post", "/v1/ask", client.post("/v1/ask"), 422),
        (
            "post",
            "/v1/ask",
            client.post(
                "/v1/ask", files=image_part(fakes.landmark_jpeg(SPHINX, 1)), data={"question": "q" * 900}
            ),
            422,
        ),
        ("get", "/v1/landmarks/{landmark_id}", client.get("/v1/landmarks/lm_absent"), 404),
        ("get", "/v1/landmarks/{landmark_id}", client.get("/v1/landmarks/NOT-AN-ID"), 422),
        (
            "get",
            "/v1/evidence/images/{image_id}",
            client.get("/v1/evidence/images/img_ffffffffffffffff"),
            404,
        ),
        ("get", "/v1/evidence/images/{image_id}", client.get("/v1/evidence/images/nope"), 422),
    ]
    for method, path, response, status in cases:
        assert response.status_code == status, (path, response.text)
        _check(committed, method, path, response)


def test_answers_no_operation_lists_are_still_the_error_schema(
    tmp_path: Path, registry: LandmarkRegistry, committed: dict[str, Any]
) -> None:
    """An unknown address, a method that is not allowed, a body above the limit, a body that is not
    multipart, an unavailable pipeline and a fault of the service: each is an ``ErrorResponse``."""
    world = build_world(tmp_path, registry)
    client = world.client

    def fault(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("a fault of the service")

    validator = _validator(committed, {"$ref": "#/components/schemas/ErrorResponse"})
    general = [
        (client.get("/v1/nowhere"), 404, "not_found"),
        (client.get("/v1/health/"), 404, "not_found"),
        (client.delete("/v1/ask"), 405, "method_not_allowed"),
        (client.request("GET", "/v1/limits", content=bytes(600_000)), 413, "request_too_large"),
        (
            client.post("/v1/identify", content=b"x", headers={"Content-Type": "multipart/form-data"}),
            400,
            "malformed_request",
        ),
    ]
    world.pipeline.answer = fault  # type: ignore[method-assign]
    general.append(
        (client.post("/v1/ask", files=image_part(fakes.landmark_jpeg(SPHINX, 9))), 500, "internal_error")
    )
    for response, status, code in general:
        assert (response.status_code, response.json()["code"]) == (status, code), response.text
        assert not list(validator.iter_errors(response.json()))
    # the documented 500 and 400 of the upload operations are these same answers
    _check(committed, "post", "/v1/ask", general[-1][0])
    _check(committed, "post", "/v1/identify", general[-2][0])


def test_a_difference_outside_paths_and_schemas_is_reported(
    tmp_path: Path, committed: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    """The command, not only the test, must see a document that gained something the application
    does not generate, for example a security scheme."""
    current = cli_api.openapi_document(Settings(_env_file=None))
    changed = json.loads(json.dumps(committed))
    changed["components"]["securitySchemes"] = {"key": {"type": "apiKey", "in": "header", "name": "X-Key"}}
    assert cli_api.contract_differences(changed, current) == ["components outside schemas differ"]
    changed = json.loads(json.dumps(committed))
    changed["paths"]["/v1/health"]["get"]["summary"] = "Something else"
    changed["tags"] = []
    assert cli_api.contract_differences(changed, current) == ["path /v1/health: differs", "tags differs"]
    target = tmp_path / "with-scheme.json"
    changed = json.loads(json.dumps(committed))
    changed["components"]["securitySchemes"] = {}
    target.write_text(json.dumps(changed), encoding="utf-8")
    assert main(["openapi", "--check", "--out", str(target)]) == cli_api.EXIT_FAILED
    assert "components outside schemas differ" in capsys.readouterr().out
