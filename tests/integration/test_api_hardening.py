"""Cases found by the independent review of Milestone 10, each kept as a test: faults of the service are never
blamed on the request or described to the client, the body parser's own errors use the contract, odd but
well-formed requests are refused instead of half-read, and a strict pixel limit does not break evidence. The
service is SYNTHETIC (no model, no real photograph).
"""

from __future__ import annotations

import io
import logging
import struct
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from pydantic import ValidationError

from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import api_errors
from eye_of_ra.interfaces.api import UnsupportedConfigurationError, create_app
from tests import fakes
from tests.api_world import ApiWorld, build_world, image_part

pytestmark = pytest.mark.integration
SPHINX = "lm_great_sphinx"
ERROR_KEYS = {"code", "detail", "request_id", "errors"}
SECURITY_HEADERS = ("content-security-policy", "x-content-type-options", "x-frame-options", "referrer-policy")
LEAK = r"E:\artifacts\slice-0.2.0\gallery with the visitor's question inside"


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> ApiWorld:
    return build_world(tmp_path, registry)


def _error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body: dict[str, Any] = response.json()
    assert set(body) == ERROR_KEYS and body["code"] == code, body
    assert body["request_id"] == response.headers["x-request-id"]
    return body


# ----- faults of the service ------------------------------------------------------------------------------


@pytest.mark.parametrize("failure", [DomainError(LEAK), RuntimeError(LEAK), KeyError(LEAK), ValueError(LEAK)])
@pytest.mark.parametrize("path", ["/v1/identify", "/v1/ask"])
def test_a_fault_of_the_service_is_a_500_on_both_routes_and_says_nothing(
    world: ApiWorld, caplog: pytest.LogCaptureFixture, failure: Exception, path: str
) -> None:
    """The client keeps the default behaviour of the test client, which re-raises anything the application
    lets through: nothing may get through, or the web server would log the exception with its message."""

    def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise failure

    world.pipeline.answer = broken  # type: ignore[method-assign]
    with caplog.at_level(logging.DEBUG):
        response = world.client.post(
            path, files=image_part(fakes.landmark_jpeg(SPHINX, 2)), data={"question": "When was it built?"}
        )
    body = _error(response, 500, api_errors.INTERNAL_ERROR)
    assert body["detail"] == api_errors.INTERNAL_ERROR_DETAIL
    assert "artifacts" not in response.text and "question inside" not in response.text
    for header in SECURITY_HEADERS:  # the last-resort answer is sent like every other answer
        assert header in response.headers, header
    assert response.headers["cache-control"] == "no-store"
    # the log names the type, the request and the place, and never the message
    records = [record for record in caplog.records if record.name == "eye_of_ra.api"]
    assert len(records) == 1 and records[0].levelno == logging.ERROR
    logged = records[0].getMessage()
    assert type(failure).__name__ in logged and body["request_id"] in logged and "broken" in logged
    assert "artifacts" not in caplog.text and "question inside" not in caplog.text


def test_a_question_within_the_limit_is_never_called_invalid(world: ApiWorld) -> None:
    image = image_part(fakes.landmark_jpeg(SPHINX, 3))
    too_long = _error(
        world.client.post("/v1/ask", files=image, data={"question": "why " * 200}),
        422,
        api_errors.INVALID_QUESTION,
    )
    assert too_long["detail"] == "The question exceeds 500 characters."
    # far beyond the limit: refused with the same sentence, without being normalised first
    huge = world.client.post("/v1/ask", files=image, data={"question": "x" * 200_000})
    assert _error(huge, 422, api_errors.INVALID_QUESTION)["detail"] == too_long["detail"]
    # long only because of spacing: what counts is the question after normalisation
    spaced = world.client.post(
        "/v1/ask", files=image, data={"question": "When" + " " * 900 + "was it built?"}
    )
    assert spaced.status_code == 200 and spaced.json()["answer"]["question_intent"] != "overview"
    # nothing but control characters or spaces is no question: an overview
    for empty in ("\x00\x01\x02", "   ", "\u200b\u200b"):
        response = world.client.post("/v1/ask", files=image, data={"question": empty})
        assert response.status_code == 200 and response.json()["answer"]["question_intent"] == "overview"


def test_a_gallery_the_registry_cannot_describe_makes_the_catalogue_unavailable(
    world: ApiWorld, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def inconsistent(_self: SlicePipeline) -> Any:
        raise DomainError("gallery identities missing from the registry: lm_from_another_registry")

    monkeypatch.setattr(SlicePipeline, "catalogue", property(inconsistent))
    with caplog.at_level(logging.WARNING):
        for path in ("/v1/landmarks", f"/v1/landmarks/{SPHINX}", "/v1/landmarks"):
            body = _error(world.client.get(path), 503, api_errors.PIPELINE_UNAVAILABLE)
            assert "lm_from_another_registry" not in body["detail"]
    reasons = [
        record.getMessage() for record in caplog.records if "pipeline unavailable" in record.getMessage()
    ]
    assert len(reasons) == 1 and "lm_from_another_registry" in reasons[0]  # logged once, not per request


def test_a_setting_the_service_cannot_honour_stops_it(registry: LandmarkRegistry, world: ApiWorld) -> None:
    # Milestone 11: refused where the settings are built, for every command; and by the service for settings
    # built without validation.
    with pytest.raises(ValidationError, match="never stored"):
        Settings(_env_file=None, persist_user_images=True)
    unvalidated = Settings(_env_file=None).model_copy(update={"persist_user_images": True})
    with pytest.raises(UnsupportedConfigurationError, match="never stored"):
        create_app(lambda: world.pipeline, unvalidated)
    assert world.client.get("/v1/limits").json()["images_persisted"] is False


# ----- the body parser's own errors -----------------------------------------------------------------------


def test_bodies_that_are_not_multipart_use_the_contract(tmp_path: Path, registry: LandmarkRegistry) -> None:
    world = build_world(tmp_path, registry, max_image_bytes=4_000_000)
    client = world.client
    jpeg = fakes.landmark_jpeg(SPHINX, 4)
    cases = [
        client.post("/v1/identify", content=b"x", headers={"Content-Type": "multipart/form-data"}),
        client.post(
            "/v1/identify",
            content=b"--b\r\nContent-Disposition: form-data\r\n\r\nx\r\n--b--\r\n",
            headers={"Content-Type": "multipart/form-data; boundary=b"},
        ),
        # a question part larger than the parser accepts for a text field
        client.post("/v1/ask", files=image_part(jpeg), data={"question": "q" * 1_200_000}),
    ]
    for response in cases:
        body = _error(response, 400, api_errors.MALFORMED_REQUEST)
        assert body["detail"] == api_errors.MALFORMED_REQUEST_DETAIL  # ours, not the parser's sentence
    # a body of another kind altogether has no image field
    for response in (
        client.post("/v1/identify", json={"image": "data"}),
        client.post("/v1/ask", data={"image": "not a file", "question": "hello"}),
        client.post("/v1/identify", content=b"raw bytes", headers={"Content-Type": "image/jpeg"}),
    ):
        body = _error(response, 422, api_errors.INVALID_REQUEST)
        assert body["errors"] and all(
            set(error) == {"location", "message", "type"} for error in body["errors"]
        )
        # the framework's wording names implementation types: none of it is passed on
        for forbidden in ("UploadFile", "<class", "Value error", "pydantic", "Input should"):
            assert forbidden not in response.text, forbidden
        assert {error["message"] for error in body["errors"]} <= {
            "this field is required",
            "the value does not have the required form",
            "the value is not valid",
        }


def test_a_part_sent_twice_is_refused_instead_of_dropped(world: ApiWorld) -> None:
    good, bad = fakes.landmark_jpeg(SPHINX, 5), b"not an image"
    for files in (
        [("image", ("a.jpg", bad, "image/jpeg")), ("image", ("b.jpg", good, "image/jpeg"))],
        [("image", ("a.jpg", good, "image/jpeg")), ("image", ("b.jpg", good, "image/jpeg"))],
    ):
        for path in ("/v1/identify", "/v1/ask"):
            body = _error(world.client.post(path, files=files), 422, api_errors.INVALID_REQUEST)
            assert body["detail"] == api_errors.DUPLICATE_PARTS_DETAIL
    twice = world.client.post(
        "/v1/ask",
        files=[("image", ("a.jpg", good, "image/jpeg"))],
        data={"question": ["x" * 600, "When was it built?"]},
    )
    assert _error(twice, 422, api_errors.INVALID_REQUEST)["detail"] == api_errors.DUPLICATE_PARTS_DETAIL
    # a question sent to identify is not part of that request and is ignored, as before
    ignored = world.client.post("/v1/identify", files=image_part(good), data={"question": "anything"})
    assert ignored.status_code == 200 and "answer" not in ignored.json()


def test_addresses_and_methods_outside_the_contract(world: ApiWorld) -> None:
    client = world.client
    # no redirect: its Location would be built from the Host header of the request
    slash = client.get("/v1/health/", headers={"Host": "evil.example"}, follow_redirects=False)
    assert _error(slash, 404, api_errors.NOT_FOUND)["detail"] == "There is nothing at this address."
    assert "location" not in slash.headers and "evil.example" not in slash.text
    not_allowed = client.put("/v1/landmarks")
    assert _error(not_allowed, 405, api_errors.METHOD_NOT_ALLOWED)["detail"].startswith("This method")
    assert not_allowed.headers["allow"] == "GET"
    assert client.get("/v1/ask").headers["allow"] == "POST"
    # the body limit is the same on every address, whatever the method
    padded = client.request("GET", "/v1/health", content=bytes(world.settings.max_image_bytes + 200_000))
    assert _error(padded, 413, api_errors.REQUEST_TOO_LARGE)["detail"] == api_errors.REQUEST_TOO_LARGE_DETAIL
    assert client.request("GET", "/v1/health", content=b"small").json() == {"status": "ok"}


# ----- photographs as cameras write them ------------------------------------------------------------------


def test_a_jpeg_with_a_multi_picture_index_is_accepted(world: ApiWorld) -> None:
    buffer = io.BytesIO()
    with Image.open(io.BytesIO(fakes.landmark_jpeg(SPHINX, 6))) as photograph:
        frames = [photograph.copy(), photograph.copy().resize((160, 120))]
    frames[0].save(buffer, format="MPO", save_all=True, append_images=frames[1:])
    response = world.client.post("/v1/identify", files=image_part(buffer.getvalue(), "IMG_0001.jpg"))
    assert response.status_code == 200, response.text
    decision = response.json()["decision"]
    assert decision["status"] == "identified" and decision["hypotheses"][0]["landmark_id"] == SPHINX


def test_metadata_that_breaks_the_decoder_is_a_refused_image(
    world: ApiWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_image: Any, *_arguments: Any) -> Any:
        raise struct.error("required argument is not an integer")

    monkeypatch.setattr(Image.Image, "getexif", broken)
    response = world.client.post("/v1/identify", files=image_part(fakes.landmark_jpeg(SPHINX, 7)))
    body = _error(response, 400, api_errors.INVALID_IMAGE)
    assert "integer" not in body["detail"] and "struct" not in body["detail"]


def test_a_16_bit_greyscale_image_is_refused_with_its_own_code(world: ApiWorld) -> None:
    """Milestone 11 (D-038): Pillow would decode most of these white; the service says why it refuses."""
    buffer = io.BytesIO()
    Image.new("I;16", (16, 12), 30_000).save(buffer, format="PNG")
    response = world.client.post("/v1/identify", files=image_part(buffer.getvalue()))
    body = _error(response, 415, api_errors.UNSUPPORTED_PIXEL_FORMAT)
    assert (
        body["detail"] == "This image is 16-bit greyscale, which is not accepted. Save it as an 8-bit image."
    )


def test_a_png_whose_text_could_expand_too_far_is_a_refused_image(world: ApiWorld) -> None:
    """Second recheck of the Milestone 10 closeout: compressed text chunks of a 65 KB file cost 488 MB."""
    info = PngImagePlugin.PngInfo()
    for number in range(12):
        info.add_itxt(f"note{number}", "a" * 1_000_000, zip=True)
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24)).save(buffer, format="PNG", pnginfo=info)
    response = world.client.post("/v1/identify", files=image_part(buffer.getvalue()))
    body = _error(response, 400, api_errors.INVALID_IMAGE)
    assert body["detail"].startswith("The image carries more embedded metadata than is accepted.")


def test_text_that_starts_like_a_bitmap_is_not_an_image(world: ApiWorld) -> None:
    note = b"BM is how this note starts, and it is not an image"
    _error(world.client.post("/v1/identify", files=image_part(note)), 400, api_errors.INVALID_IMAGE)


def test_refusal_sentences_use_units_a_person_reads(tmp_path: Path, registry: LandmarkRegistry) -> None:
    small = build_world(tmp_path / "small", registry, max_image_bytes=20_000, max_image_pixels=1000)
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(buffer, format="PNG")
    pixels = _error(
        small.client.post("/v1/identify", files=image_part(buffer.getvalue())),
        413,
        api_errors.IMAGE_TOO_MANY_PIXELS,
    )
    assert pixels["detail"] == "The image has more than 1000 pixels."
    default = build_world(tmp_path / "default", registry, max_image_bytes=20 * 1024 * 1024)
    wide = io.BytesIO()
    Image.new("L", (10_000, 6_000), 255).save(wide, format="PNG")
    megapixels = _error(
        default.client.post("/v1/identify", files=image_part(wide.getvalue())),
        413,
        api_errors.IMAGE_TOO_MANY_PIXELS,
    )
    assert megapixels["detail"] == "The image has more than 24 megapixels."


# ----- evidence under a strict pixel limit ----------------------------------------------------------------


def test_a_strict_pixel_limit_does_not_break_reference_photographs(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    """The gallery photographs of the synthetic service have 640 x 480 pixels. With a limit below that, an
    upload of that size is refused and the reference photographs are still served."""
    world = build_world(tmp_path, registry, max_image_pixels=100_000)
    gallery_id = world.gallery_ids[0]
    assert world.client.get(f"/v1/evidence/images/{gallery_id}").status_code == 200
    refused = world.client.post("/v1/identify", files=image_part(fakes.landmark_jpeg(SPHINX, 8)))
    _error(refused, 413, api_errors.IMAGE_TOO_MANY_PIXELS)
    small = io.BytesIO()
    with Image.open(io.BytesIO(fakes.landmark_jpeg(SPHINX, 8))) as photograph:
        photograph.resize((320, 240)).save(small, format="JPEG")
    accepted = world.client.post("/v1/identify", files=image_part(small.getvalue()))
    assert accepted.status_code == 200
    for item in accepted.json()["visual_evidence"]:
        again = world.client.get(item["thumbnail_url"])
        assert again.status_code == 200 and again.content == world.client.get(item["thumbnail_url"]).content
    assert world.client.get(f"/v1/evidence/images/{world.gallery_ids[-1]}").status_code == 200


def test_the_application_is_usable_with_the_default_test_client(world: ApiWorld) -> None:
    """Nothing in these tests relies on swallowed server exceptions: the world's client re-raises them."""
    assert isinstance(world.client, TestClient)
    assert world.client.get("/v1/health").json() == {"status": "ok"}


def test_the_body_parser_does_not_log_what_it_read(world: ApiWorld, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        for body in (b"--b\r\nX@: y\r\n\r\nz", b"--wrong\r\nContent-Disposition: form-data\r\n\r\nx"):
            response = world.client.post(
                "/v1/identify", content=body, headers={"Content-Type": "multipart/form-data; boundary=b"}
            )
            assert response.status_code in {400, 422}
    assert logging.getLogger("python_multipart").getEffectiveLevel() >= logging.ERROR
    assert not [record for record in caplog.records if record.name.startswith("python_multipart")]


UNDECODABLE_TYPES = [("image/gif",), ("image/jpg",), ("IMAGE/JPEG",), ("image/jpeg ",)]


@pytest.mark.parametrize("types", UNDECODABLE_TYPES)
def test_image_types_without_a_decoder_stop_the_service(
    registry: LandmarkRegistry, world: ApiWorld, types: tuple[str, ...]
) -> None:
    settings = Settings(_env_file=None, allowed_mime_types=types)
    with pytest.raises(UnsupportedConfigurationError, match="allowed_mime_types"):
        create_app(lambda: world.pipeline, settings)
    assert create_app(lambda: world.pipeline, Settings(_env_file=None, allowed_mime_types=("image/png",)))


@pytest.mark.parametrize("types", [(), ("image/png", "image/png")])
def test_an_empty_or_repeated_list_of_image_types_is_refused_where_settings_are_built(
    types: tuple[str, ...],
) -> None:
    """Milestone 11: refused by ``Settings`` itself, so by every command."""
    with pytest.raises(ValidationError, match="distinct image types"):
        Settings(_env_file=None, allowed_mime_types=types)


def test_the_contract_command_reports_settings_it_cannot_build(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    from eye_of_ra.interfaces import cli_api  # noqa: PLC0415
    from eye_of_ra.interfaces.cli import main  # noqa: PLC0415

    monkeypatch.setenv("EYE_OF_RA_PERSIST_USER_IMAGES", "true")
    assert main(["openapi", "--check", "--out", str(tmp_path / "x.json")]) == cli_api.EXIT_USAGE
    captured = capsys.readouterr()  # Milestone 11: refused before the command runs, like every command
    assert captured.err == (
        "error: invalid configuration: persist_user_images: storing uploads is not implemented; uploads are "
        "never stored\n"
    )
    assert captured.out == "" and not (tmp_path / "x.json").exists()
    monkeypatch.delenv("EYE_OF_RA_PERSIST_USER_IMAGES")
    monkeypatch.setenv("EYE_OF_RA_ALLOWED_MIME_TYPES", '["image/gif"]')
    assert main(["openapi", "--check", "--out", str(tmp_path / "x.json")]) == cli_api.EXIT_USAGE
    assert capsys.readouterr().err.startswith("error: invalid configuration: allowed_mime_types: ")
