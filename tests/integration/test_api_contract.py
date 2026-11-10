"""The `/v1` response contract of Milestone 7 (commit 735d097) still holds (Milestone 8 correction, §9).

``M7_CONTRACT`` was generated from the response models of ``interfaces/api.py`` as committed in 735d097:
every model, every field, its type and whether it is required. Milestone 8 may add optional fields and new
models; it may not remove or retype anything a Milestone 7 client reads. The behavioural tests pin what the
existing fields mean: ``answer.text`` is the cited sentences joined, and the template answer policy returns
exactly what Milestone 7 returned. Fixtures are SYNTHETIC.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from eye_of_ra.adapters.image_store import ImageStore, PillowDecoder
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.application.pipeline import GalleryProvenance, SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.answers import AnswerPolicy, compose_answer
from eye_of_ra.domain.recognition import AbstentionPolicy
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import api
from tests import fakes

pytestmark = pytest.mark.integration
DECODER = PillowDecoder(max_bytes=5_000_000, max_pixels=50_000_000, allowed_mimes=("image/jpeg",))
SPHINX = "lm_great_sphinx"
M7_ROUTES = ("/v1/health", "/v1/version", "/v1/identify", "/v1/ask")
M7_CONTRACT: dict[str, dict[str, tuple[str, bool]]] = {
    "HypothesisOut": {
        "landmark_id": ("str", True),
        "site_id": ("str", True),
        "score": ("float", True),
        "confidence": ("float", True),
    },
    "DecisionOut": {
        "status": ("str", True),
        "reason": ("str | None", True),
        "level": ("str | None", True),
        "confidence": ("float | None", True),
        "hypotheses": ("list[HypothesisOut]", True),
    },
    "ImageEvidenceOut": {
        "image_id": ("str", True),
        "landmark_id": ("str", True),
        "similarity": ("float", True),
        "view_type": ("str", True),
        "source_url": ("str", True),
        "license": ("str", True),
        "attribution_text": ("str | None", True),
        "source_group_id": ("str | None", False),
        "rank": ("int | None", False),
    },
    "SiteHintOut": {
        "site_id": ("str", True),
        "candidate_landmark_ids": ("list[str]", True),
        "reason": ("str", True),
    },
    "TextEvidenceOut": {
        "chunk_id": ("str", True),
        "doc_id": ("str", True),
        "landmark_id": ("str", True),
        "text": ("str", True),
        "source_url": ("str", True),
        "license": ("str", True),
        "attribution_text": ("str", True),
        "lang": ("str", True),
        "score": ("float", True),
        "section": ("str | None", False),
        "scope": ("str | None", False),
        "support": ("float | None", False),
        "related_landmark_ids": ("list[str]", False),
    },
    "CitationOut": {"label": ("str", True), "evidence_id": ("str", True), "sentence_index": ("int", True)},
    "AnswerOut": {
        "text": ("str", True),
        "sentences": ("list[str]", True),
        "citations": ("list[CitationOut]", True),
        "abstained": ("bool", True),
        "abstain_reason": ("str | None", True),
        "lang": ("str", True),
    },
    "VersionsOut": {
        "api": ("str", True),
        "package": ("str", True),
        "model_id": ("str", True),
        "gallery_size": ("int", True),
        "license_table": ("str", True),
        "recognizer": ("str | None", False),
        "rule": ("str | None", False),
        "threshold": ("float | None", False),
        "min_margin": ("float | None", False),
        "dataset_version": ("str | None", False),
        "split_version": ("str | None", False),
        "manifest_sha256": ("str | None", False),
        "calibrated_at": ("str | None", False),
        "text_retriever": ("str | None", False),
        "fusion_policy": ("str | None", False),
    },
    "IdentifyResponse": {
        "request_id": ("str", True),
        "decision": ("DecisionOut", True),
        "visual_evidence": ("list[ImageEvidenceOut]", True),
        "versions": ("VersionsOut", True),
        "timings_ms": ("dict[str, float]", True),
        "site_hint": ("SiteHintOut | None", False),
        "coverage_flags": ("list[str]", False),
    },
    "AskResponse": {
        "request_id": ("str", True),
        "decision": ("DecisionOut", True),
        "visual_evidence": ("list[ImageEvidenceOut]", True),
        "versions": ("VersionsOut", True),
        "timings_ms": ("dict[str, float]", True),
        "site_hint": ("SiteHintOut | None", False),
        "coverage_flags": ("list[str]", False),
        "text_evidence": ("list[TextEvidenceOut]", True),
        "answer": ("AnswerOut", True),
    },
}


def _current() -> dict[str, dict[str, tuple[str, bool]]]:
    models: dict[str, dict[str, tuple[str, bool]]] = {}
    for name, value in vars(api).items():
        if isinstance(value, type) and issubclass(value, BaseModel) and value.__module__ == api.__name__:
            models[name] = {
                field: (
                    str(info.annotation)
                    .replace(f"{api.__name__}.", "")
                    .replace("<class '", "")
                    .replace("'>", ""),
                    info.is_required(),
                )
                for field, info in value.model_fields.items()
            }
    return models


def test_no_milestone_7_model_or_field_was_removed_or_retyped() -> None:
    current = _current()
    for model, fields in M7_CONTRACT.items():
        assert model in current, f"response model {model} was removed"
        for field, expected in fields.items():
            assert current[model].get(field) == expected, f"{model}.{field} changed from {expected}"


def test_every_field_added_since_milestone_7_is_optional() -> None:
    added = 0
    for model, fields in _current().items():
        for field, (_kind, required) in fields.items():
            if model in M7_CONTRACT and field not in M7_CONTRACT[model]:
                added += 1
                assert not required, f"{model}.{field} is new and required"
    assert added >= 6  # status, claims, notices, verification issues, intent, text with notices


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> dict[str, Any]:
    store = ImageStore(tmp_path)
    encoder = fakes.ColourEncoder()
    vectors, ids, landmarks, provenance = [], [], [], {}
    for landmark in fakes.LANDMARK_COLOURS:
        for seed in range(3):
            decoded, _ = DECODER.decode(fakes.landmark_jpeg(landmark, seed))
            stored = store.save(decoded)
            vectors.append(encoder.encode([decoded])[0])
            ids.append(stored.image_id)
            landmarks.append(landmark)
            provenance[stored.image_id] = GalleryProvenance(
                stored.image_id, landmark, ViewType.FACADE, "https://example.invalid/x", "CC0-1.0", None
            )
    index = NumpyGalleryIndex(np.asarray(vectors, dtype=np.float32), ids, landmarks, encoder.model_id)
    return {"registry": registry, "encoder": encoder, "index": index, "provenance": provenance}


def _client(world: dict[str, Any], policy: AnswerPolicy) -> tuple[TestClient, SlicePipeline]:
    chunks = [
        fakes.chunk(
            landmark,
            0,
            f"The monument {landmark} is a synthetic landmark located in Giza. It was built in 1477.",
        )
        for landmark in fakes.LANDMARK_COLOURS
    ]
    pipeline = SlicePipeline(
        world["registry"],
        world["encoder"],
        world["index"],
        fakes.FakeRetriever(chunks),
        AbstentionPolicy(0.5, 0.05),
        world["provenance"],
        answer_policy=policy,
    )
    settings = Settings(_env_file=None, max_image_bytes=200_000)
    return TestClient(api.create_app(lambda: pipeline, settings)), pipeline


def _ask(client: TestClient, question: str | None, payload: bytes) -> dict[str, Any]:
    data = {"question": question} if question is not None else {}
    response = client.post("/v1/ask", files={"image": ("q.jpg", payload, "image/jpeg")}, data=data)
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_routes_and_milestone_7_keys_are_served(world: dict[str, Any]) -> None:
    client, _pipeline = _client(world, AnswerPolicy.GROUNDED)
    served = {getattr(route, "path", "") for route in client.app.routes}  # type: ignore[attr-defined]
    assert set(M7_ROUTES) <= served
    body = _ask(client, None, fakes.landmark_jpeg(SPHINX, 31))
    assert set(M7_CONTRACT["AskResponse"]) <= set(body)
    assert set(M7_CONTRACT["AnswerOut"]) <= set(body["answer"])
    assert set(M7_CONTRACT["DecisionOut"]) <= set(body["decision"])
    assert set(M7_CONTRACT["VersionsOut"]) <= set(body["versions"])
    assert body["text_evidence"] and body["visual_evidence"] and body["answer"]["citations"]
    for item in body["text_evidence"]:
        assert set(M7_CONTRACT["TextEvidenceOut"]) <= set(item)
    for item in body["visual_evidence"]:
        assert set(M7_CONTRACT["ImageEvidenceOut"]) <= set(item)
    for citation in body["answer"]["citations"]:
        assert set(citation) == set(M7_CONTRACT["CitationOut"])
    identify = client.post(
        "/v1/identify", files={"image": ("q.jpg", fakes.landmark_jpeg(SPHINX, 31), "image/jpeg")}
    )
    assert identify.status_code == 200 and set(M7_CONTRACT["IdentifyResponse"]) <= set(identify.json())


@pytest.mark.parametrize("question", [None, "Who painted the ceiling?", "When was it built?"])
def test_answer_text_is_the_cited_sentences_under_either_policy(
    world: dict[str, Any], question: str | None
) -> None:
    """The Milestone 4 to 7 meaning of ``answer.text``: the sentences joined, each of them cited. Notices
    are uncited remarks, so they are served in ``notices`` and ``text_with_notices``, never in ``text``."""
    for policy in (AnswerPolicy.TEMPLATE, AnswerPolicy.GROUNDED):
        client, _pipeline = _client(world, policy)
        answer = _ask(client, question, fakes.landmark_jpeg(SPHINX, 32))["answer"]
        assert answer["text"] == " ".join(answer["sentences"]) and answer["sentences"]
        labels = {citation["label"] for citation in answer["citations"]}
        for sentence in answer["sentences"]:  # every sentence carries a label that resolves (AC-8, AC-9)
            found = set(re.findall(r"\[([VT]\d+)\]", sentence))
            assert found and found <= labels
        for notice in answer["notices"]:
            assert notice["text"] not in answer["text"] and notice["text"] in answer["text_with_notices"]
    grounded = _ask(
        _client(world, AnswerPolicy.GROUNDED)[0], "Who painted the ceiling?", fakes.landmark_jpeg(SPHINX, 32)
    )
    assert grounded["answer"]["notices"], "an unanswered question is explained by a notice, not by the text"


def test_the_template_policy_returns_the_milestone_7_answer(world: dict[str, Any]) -> None:
    client, pipeline = _client(world, AnswerPolicy.TEMPLATE)
    payload = fakes.landmark_jpeg(SPHINX, 33)
    decoded, _meta = DECODER.decode(payload)
    for question in (None, "When was it built?"):
        body = _ask(client, question, payload)
        answer = body["answer"]
        expected = compose_answer(pipeline.answer(decoded, question).pack, world["registry"], question)
        assert answer["sentences"] == list(expected.sentences) and answer["text"] == expected.text
        assert answer["abstained"] is False and answer["abstain_reason"] is None and answer["lang"] == "en"
        # the fields added in Milestone 8 are empty or neutral under the Milestone 7 policy
        assert answer["claims"] == [] and answer["notices"] == [] and answer["verification_issues"] == []
        assert answer["text_with_notices"] == answer["text"] and answer["status"] == "answered"
        assert body["versions"]["answer_policy"] == "template"


def test_unknown_images_and_errors_keep_their_milestone_7_shape(world: dict[str, Any]) -> None:
    client, _pipeline = _client(world, AnswerPolicy.GROUNDED)
    unknown = _ask(client, "When was it built?", fakes.distractor_jpeg(9))
    assert unknown["decision"]["status"] == "unknown" and unknown["text_evidence"] == []
    answer = unknown["answer"]
    assert answer["abstained"] is True and answer["text"] == "" and answer["sentences"] == []
    assert answer["citations"] == [] and isinstance(answer["abstain_reason"], str)
    assert answer["status"] == "abstained" and answer["claims"] == [] and answer["text_with_notices"] == ""
    image = ("q.jpg", fakes.landmark_jpeg(SPHINX, 34), "image/jpeg")
    too_long = client.post("/v1/ask", files={"image": image}, data={"question": "x" * 5000})
    assert too_long.status_code == 422
    not_an_image = client.post("/v1/ask", files={"image": ("q.jpg", b"not an image", "image/jpeg")})
    assert not_an_image.status_code in {400, 415}
