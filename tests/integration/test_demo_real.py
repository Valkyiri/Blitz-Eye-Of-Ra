"""The demonstration over the real slice-0.2.0 service: real encoder, real gallery, real corpus, through HTTP.

Runs only with ``EYE_OF_RA_RUN_MODEL_TESTS=1`` and the git-ignored 0.2.0 artifacts present. Every photograph
uploaded here is a **calibration-split** image (the pins of ``test_pipeline_real``), checked against the
manifest before any image file is opened: the frozen test split and the reserved holdout are never read
(D-033). The stored JPEG bytes are uploaded as a browser would upload them.
"""

from __future__ import annotations

import io
import json
import os
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from PIL import Image

from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.config.settings import Settings
from eye_of_ra.interfaces import cli_api
from eye_of_ra.interfaces.api import create_app
from tests.conftest import REPO_ROOT
from tests.integration.test_pipeline_real import (
    ACCEPTED_KNOWN,
    ARTIFACTS_020,
    MANIFEST_DIR_020,
    PINNED_SPLIT,
    REJECTED_UNKNOWN,
    SPEC_020,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("EYE_OF_RA_RUN_MODEL_TESTS") != "1",
        reason="set EYE_OF_RA_RUN_MODEL_TESTS=1 to run the real encoder on the real slice artifacts",
    ),
    pytest.mark.skipif(
        not ((ARTIFACTS_020 / "gallery").exists() and (ARTIFACTS_020 / "calibration.json").exists()),
        reason="slice-0.2.0 gallery and calibration not built in this checkout",
    ),
]
SUPPORTED = ("lm_great_sphinx", "lm_hatshepsut_temple", "lm_abu_simbel_great_temple", "lm_qaitbay_citadel")
WEAK_MATCH = {"img_d3af56e5ed1a536e": "lm_hatshepsut_temple"}
"""A calibration photograph the deployed thresholds accept with a rescaled score below 0.5."""


@pytest.fixture(scope="module")
def service() -> dict[str, Any]:
    from eye_of_ra.interfaces.composition import build_pipeline, make_store  # noqa: PLC0415 - torch when enabled

    pinned = {**ACCEPTED_KNOWN, **REJECTED_UNKNOWN, **WEAK_MATCH}
    records = {
        str(record.get("image_id")): record
        for record in read_manifest_records(MANIFEST_DIR_020 / "manifest.jsonl")
        if record.get("image_id") in pinned
    }
    # Checked before any image file is opened: never a test image, never a holdout image.
    assert {record.get("split") for record in records.values()} == {PINNED_SPLIT} and len(records) == len(
        pinned
    )
    settings = Settings(_env_file=None, slice_spec_path=SPEC_020)
    pipeline = build_pipeline(settings)
    store = make_store(settings)
    photographs = {image_id: store.path_for(image_id).read_bytes() for image_id in pinned}
    contract = json.loads((REPO_ROOT / cli_api.CONTRACT_PATH).read_text(encoding="utf-8"))
    return {
        "client": TestClient(create_app(lambda: pipeline, settings)),
        "photographs": photographs,
        "contract": contract,
        "gallery_size": pipeline.gallery_size,
    }


def _upload(service: dict[str, Any], image_id: str) -> dict[str, tuple[str, bytes, str]]:
    return {"image": ("photograph", service["photographs"][image_id], "image/jpeg")}


def _validate(service: dict[str, Any], method: str, path: str, response: Any) -> None:
    document = service["contract"]
    schema = document["paths"][path][method]["responses"][str(response.status_code)]["content"][
        "application/json"
    ]["schema"]
    validator = Draft202012Validator({**schema, "components": document["components"]})
    errors = sorted(validator.iter_errors(response.json()), key=str)
    assert not errors, f"{method.upper()} {path}: {errors[0].message}"


def test_the_catalogue_is_the_four_landmarks_of_the_slice(service: dict[str, Any]) -> None:
    client = service["client"]
    response = client.get("/v1/landmarks")
    assert response.status_code == 200
    _validate(service, "get", "/v1/landmarks", response)
    body = response.json()
    assert sorted(item["id"] for item in body["landmarks"]) == sorted(SUPPORTED) and body["count"] == 4
    assert body["dataset_version"] == "0.2.0"
    assert sum(item["reference_images"] for item in body["landmarks"]) == service["gallery_size"] == 232
    for item in body["landmarks"]:
        assert item["name_en"] and item["name_ar"] and item["text_sources"] >= 3
        assert item["validation_status"] == "unvalidated"
        detail = client.get(f"/v1/landmarks/{item['id']}")
        _validate(service, "get", "/v1/landmarks/{landmark_id}", detail)
        sources = detail.json()["sources"]
        assert len(sources) == item["text_sources"]
        for source in sources:
            assert source["url"].startswith("https://") and source["license"] and source["publisher"]
            assert re.search(r"wikipedia\.org|wikidata\.org|wikivoyage\.org", source["url"])
    assert client.get("/v1/landmarks/lm_karnak_temple").status_code == 404  # a place outside the slice


def test_t4_each_landmark_has_the_location_its_cited_wikidata_item_records(service: dict[str, Any]) -> None:
    """Tourism product T4 on the composed service: the corpus's own coordinate statements, one source each,
    not cross-checked; for Abu Simbel the cited item is the site."""
    body = service["client"].get("/v1/landmarks").json()
    found = {item["id"]: item["location"] for item in body["landmarks"]}
    recorded = {
        "lm_great_sphinx": ("Q130958", 29.97527, 31.13768, "landmark"),
        "lm_hatshepsut_temple": ("Q660692", 25.73806, 32.60694, "landmark"),
        "lm_abu_simbel_great_temple": ("Q134140", 22.33694, 31.62556, "site"),
        "lm_qaitbay_citadel": ("Q1938065", 31.213, 29.8852, "landmark"),
    }
    for landmark_id, (item, latitude, longitude, scope) in recorded.items():
        location = found[landmark_id]
        assert (location["item"], location["latitude"], location["longitude"], location["scope"]) == (
            item,
            latitude,
            longitude,
            scope,
        )
        assert location["validation"] == "single_source" and location["independent_sources"] == 1
        assert location["source_license"] == "CC0-1.0" and location["source_precision"] is None
        assert location["source_url"].startswith(f"https://www.wikidata.org/w/index.php?title={item}&oldid=")


def test_known_photographs_are_identified_and_answered_from_cited_sources(service: dict[str, Any]) -> None:
    client = service["client"]
    for image_id, landmark_id in ACCEPTED_KNOWN.items():
        identify = client.post("/v1/identify", files=_upload(service, image_id))
        assert identify.status_code == 200, identify.text
        _validate(service, "post", "/v1/identify", identify)
        result = identify.json()
        assert result["decision"]["status"] == "identified", (image_id, result["decision"])
        assert result["decision"]["hypotheses"][0]["landmark_id"] == landmark_id
        assert result["versions"]["dataset_version"] == "0.2.0" and result["versions"]["contract"] == "1.3.0"
        assert result["visual_evidence"]
        for item in result["visual_evidence"]:
            assert item["landmark_id"] == landmark_id and item["license"]
            assert item["source_url"].startswith("https://commons.wikimedia.org/wiki/File:")
            thumbnail = client.get(item["thumbnail_url"])
            assert thumbnail.status_code == 200
            with Image.open(io.BytesIO(thumbnail.content)) as reduced:
                assert reduced.format == "JPEG" and max(reduced.size) <= 360

        overview = client.post("/v1/ask", files=_upload(service, image_id))
        assert overview.status_code == 200, overview.text
        _validate(service, "post", "/v1/ask", overview)
        assert overview.json()["answer"]["question_intent"] == "overview"
        assert overview.json()["answer"]["sentences"]

        ask = client.post(
            "/v1/ask", files=_upload(service, image_id), data={"question": "When was it built?"}
        )
        assert ask.status_code == 200, ask.text
        _validate(service, "post", "/v1/ask", ask)
        body = ask.json()
        answer = body["answer"]
        assert body["decision"]["hypotheses"][0]["landmark_id"] == landmark_id
        assert answer["abstained"] is False and answer["sentences"]
        evidence = {item["image_id"] for item in body["visual_evidence"]} | {
            item["chunk_id"] for item in body["text_evidence"]
        }
        labels = {citation["label"] for citation in answer["citations"]}
        assert all(citation["evidence_id"] in evidence for citation in answer["citations"])
        for sentence in answer["sentences"]:
            found = set(re.findall(r"\[([VT]\d+)\]", sentence))
            assert found and found <= labels
        # word for word, whitespace aside: the verifier's own rule (a passage keeps its line breaks)
        passages = {item["chunk_id"]: " ".join(item["text"].split()) for item in body["text_evidence"]}
        for claim in answer["claims"]:
            if claim["kind"] == "source_statement":
                quote = " ".join(claim["quote"].split())
                assert quote and any(quote in passages[i] for i in claim["evidence_ids"])
                assert claim["verification"]["verbatim_integrity"] == "passed"
        for item in body["text_evidence"]:
            assert item["source_url"].startswith("https://") and item["attribution_text"] and item["license"]


def test_a_weak_match_is_identified_with_its_caveat(service: dict[str, Any]) -> None:
    client = service["client"]
    for image_id, landmark_id in WEAK_MATCH.items():
        identify = client.post("/v1/identify", files=_upload(service, image_id)).json()
        decision = identify["decision"]
        assert decision["status"] == "identified"
        assert decision["hypotheses"][0]["landmark_id"] == landmark_id
        assert 0.0 < decision["confidence"] < 0.5
        assert "low_confidence_identification" in identify["coverage_flags"]
        ask = client.post(
            "/v1/ask", files=_upload(service, image_id), data={"question": "When was it built?"}
        )
        _validate(service, "post", "/v1/ask", ask)
        answer = ask.json()["answer"]
        assert answer["status"] == "qualified"  # answered, with the caveat stated
        assert "low_confidence_identification" in [notice["code"] for notice in answer["notices"]]


def test_lookalikes_and_unrelated_photographs_are_reported_unknown(service: dict[str, Any]) -> None:
    client = service["client"]
    for image_id, description in REJECTED_UNKNOWN.items():
        identify = client.post("/v1/identify", files=_upload(service, image_id))
        assert identify.status_code == 200
        _validate(service, "post", "/v1/identify", identify)
        result = identify.json()
        assert result["decision"]["status"] == "unknown", (description, result["decision"])
        assert result["decision"]["confidence"] is None and result["visual_evidence"] == []
        ask = client.post("/v1/ask", files=_upload(service, image_id), data={"question": "What is this?"})
        _validate(service, "post", "/v1/ask", ask)
        answer = ask.json()["answer"]
        assert answer["status"] == "abstained" and answer["sentences"] == [] and answer["citations"] == []
        assert ask.json()["text_evidence"] == []


def test_only_gallery_photographs_are_served_as_evidence(service: dict[str, Any]) -> None:
    client = service["client"]
    for image_id in [*ACCEPTED_KNOWN, *REJECTED_UNKNOWN, *WEAK_MATCH]:  # in the store, not in the gallery
        response = client.get(f"/v1/evidence/images/{image_id}")
        assert response.status_code == 404 and response.json()["code"] == "evidence_image_not_found"
