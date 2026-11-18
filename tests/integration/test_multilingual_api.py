"""Questions in four languages through the HTTP API (tourism product T2), on the SYNTHETIC service: the
``locale`` field, the ``question`` object of the answer, and the guarantees around them. Without ``locale``
everything is as before; with it a question is answered with the evidence and citations of its English form,
or not answered at all."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.application.multilingual import AMBIGUOUS_REASON, NOT_UNDERSTOOD_REASON
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.api import API_CONTRACT_VERSION
from eye_of_ra.interfaces.api_errors import INVALID_REQUEST, LOCALE_DETAIL
from tests import fakes
from tests.api_world import ApiWorld, build_world, image_part

pytestmark = pytest.mark.integration
SPHINX = "lm_great_sphinx"
BUILT = {
    "fr": "Quand a-t-il été construit ?",
    "es": "¿Cuándo se construyó?",
    "ar": "متى بُني؟",
}
VOLATILE = ("request_id", "timings_ms", "question")


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> ApiWorld:
    return build_world(tmp_path_factory.mktemp("multilingual"), registry)


def _ask(world: ApiWorld, question: str | None, locale: str | None, photo: bytes | None = None) -> Any:
    data: dict[str, str] = {}
    if question is not None:
        data["question"] = question
    if locale is not None:
        data["locale"] = locale
    image = photo if photo is not None else fakes.landmark_jpeg(SPHINX, 61)
    return world.client.post("/v1/ask", files=image_part(image), data=data)


def _stable(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key not in VOLATILE}


def test_without_a_locale_the_answer_is_as_before(world: ApiWorld) -> None:
    plain = _ask(world, "When was it built?", None)
    assert plain.status_code == 200 and plain.json()["question"] is None
    english = _ask(world, "When was it built?", "en")
    assert english.json()["question"]["status"] == "as_asked"
    assert english.json()["question"]["query"] == "When was it built?"
    assert english.json()["question"]["review"] == "source"
    assert _stable(english.json()) == _stable(plain.json())


@pytest.mark.parametrize("locale", sorted(BUILT))
def test_a_question_in_another_language_is_answered_from_its_english_form(
    world: ApiWorld, locale: str
) -> None:
    reference = _ask(world, "When was it built?", None).json()
    response = _ask(world, BUILT[locale], locale)
    assert response.status_code == 200
    body = response.json()
    question = body["question"]
    assert question["locale"] == locale and question["status"] == "interpreted"
    assert (question["intent"], question["query"]) == ("build_date", "When was it built?")
    assert question["review"] == "draft" and question["unrecognized_words"] == 0
    # the same evidence, the same statements, the same citations: nothing is translated
    for part in ("decision", "visual_evidence", "text_evidence", "answer"):
        assert body[part] == reference[part], part
    assert body["answer"]["claims"] and all(item["lang"] == "en" for item in body["text_evidence"])


def test_a_question_not_understood_is_not_answered(world: ApiWorld) -> None:
    body = _ask(world, "Pourquoi le Sphinx n'a-t-il pas de nez ?", "fr").json()
    question = body["question"]
    assert (question["status"], question["query"], question["intent"]) == ("not_understood", None, None)
    assert question["unrecognized_words"] >= 1
    assert "nez" not in str(question), "the words that were not understood are never echoed"
    assert body["decision"]["status"] == "identified" and body["visual_evidence"], (
        "the photograph is identified"
    )
    answer = body["answer"]
    assert answer["abstained"] and answer["abstain_reason"] == NOT_UNDERSTOOD_REASON
    assert answer["sentences"] == [] and answer["claims"] == [] and body["text_evidence"] == []


def test_an_ambiguous_question_is_not_answered(world: ApiWorld) -> None:
    body = _ask(world, "¿Cuándo y quién lo construyó?", "es").json()
    assert body["question"]["status"] == "ambiguous"
    assert body["answer"]["abstained"] and body["answer"]["abstain_reason"] == AMBIGUOUS_REASON
    assert body["text_evidence"] == [] and body["answer"]["claims"] == []


def test_a_question_in_english_on_another_page_is_answered_as_english(world: ApiWorld) -> None:
    reference = _ask(world, "Who built it?", None).json()
    body = _ask(world, "Who built it?", "ar").json()
    assert (body["question"]["status"], body["question"]["query"]) == ("english", "Who built it?")
    assert body["answer"] == reference["answer"]


def test_an_unknown_photograph_is_named_in_no_language(world: ApiWorld, registry: LandmarkRegistry) -> None:
    names = [name for landmark in registry.landmarks for name in (landmark.name_en, landmark.name_ar)]
    for locale, question in BUILT.items():
        body = _ask(world, question, locale, fakes.distractor_jpeg(3)).json()
        assert body["decision"]["status"] == "unknown", locale
        assert body["answer"]["claims"] == [] and body["text_evidence"] == []
        text = body["answer"]["text_with_notices"] + str(body["answer"]["abstain_reason"])
        assert not [name for name in names if name in text], locale
    refused = _ask(world, "Pourquoi ?", "fr", fakes.distractor_jpeg(3)).json()
    assert refused["decision"]["status"] == "unknown" and refused["answer"]["claims"] == []


@pytest.mark.parametrize("locale", ["de", "EN", "fr-FR", "<script>alert(1)</script>", "ar ", "zh"])
def test_an_unsupported_locale_is_refused_without_echoing_it(world: ApiWorld, locale: str) -> None:
    response = _ask(world, "Quand a-t-il été construit ?", locale)
    assert response.status_code == 422
    body = response.json()
    assert (body["code"], body["detail"], body["errors"]) == (INVALID_REQUEST, LOCALE_DETAIL, [])
    assert "script" not in response.text and "fr-FR" not in response.text


def test_an_empty_locale_is_no_locale(world: ApiWorld) -> None:
    response = _ask(world, "When was it built?", "")
    assert response.status_code == 200 and response.json()["question"] is None


def test_two_locale_parts_are_refused(world: ApiWorld) -> None:
    photo = image_part(fakes.landmark_jpeg(SPHINX, 61))["image"]
    response = world.client.post(
        "/v1/ask",
        files=[("image", photo), ("locale", (None, "fr")), ("locale", (None, "ar"))],
        data={"question": "Quand a-t-il été construit ?"},
    )
    assert response.status_code == 422 and response.json()["code"] == INVALID_REQUEST


def test_the_contract_documents_the_locale_and_the_reading(world: ApiWorld) -> None:
    document = world.client.get("/v1/openapi.json").json()
    # the locale came in 1.2.0 (T2); later minor versions only add to it (T4: 1.3.0, T5: 1.4.0, T6: 1.5.0)
    assert document["info"]["version"] == API_CONTRACT_VERSION and API_CONTRACT_VERSION >= "1.2.0"
    schemas = document["components"]["schemas"]
    form = next(name for name in schemas if name.startswith("Body_ask"))
    assert "locale" in schemas[form]["properties"]
    assert "question" in schemas["AskResponse"]["properties"]
    assert {"locale", "status", "intent", "query", "review"} <= set(schemas["QuestionOut"]["properties"])


def test_identify_takes_no_locale(world: ApiWorld) -> None:
    response = world.client.post(
        "/v1/identify", files=image_part(fakes.landmark_jpeg(SPHINX, 61)), data={"locale": "fr"}
    )
    assert response.status_code == 200 and "question" not in response.json()


def test_the_lexicon_is_read_when_the_service_starts(tmp_path: Path, registry: LandmarkRegistry) -> None:
    from eye_of_ra.adapters.question_lexicon import LexiconFileError  # noqa: PLC0415 - only this test
    from eye_of_ra.config.settings import Settings  # noqa: PLC0415
    from eye_of_ra.interfaces.api import create_app  # noqa: PLC0415

    broken = tmp_path / "lexicon.json"
    broken.write_text("{}", encoding="utf-8")
    world = build_world(tmp_path / "world", registry)
    settings = Settings(_env_file=None, question_lexicon_path=broken)
    with pytest.raises(LexiconFileError):
        create_app(lambda: world.pipeline, settings)


def test_for_an_unknown_photograph_nothing_searched_and_no_name_is_returned(world: ApiWorld) -> None:
    named = "En quelle année le Grand Sphinx de Gizeh a-t-il été construit ?"
    body = _ask(world, named, "fr", fakes.distractor_jpeg(3)).json()
    assert body["decision"]["status"] == "unknown"
    question = body["question"]
    assert (question["status"], question["intent"]) == ("interpreted", "build_date")
    assert question["query"] is None and question["mentioned_landmark_ids"] == []
    known = _ask(world, named, "fr").json()["question"]
    assert known["query"] == "When was the Great Sphinx of Giza built?"
    assert known["mentioned_landmark_ids"] == [SPHINX]


def test_a_refused_question_keeps_no_flag_about_passages_it_does_not_return(world: ApiWorld) -> None:
    from eye_of_ra.application.multilingual import TEXT_FLAGS  # noqa: PLC0415 - only this test

    body = _ask(world, "Pourquoi le Sphinx n'a-t-il pas de nez ?", "fr").json()
    assert body["text_evidence"] == [] and not set(body["coverage_flags"]) & TEXT_FLAGS


def test_an_overview_that_names_another_landmark_is_not_the_photographs_overview(world: ApiWorld) -> None:
    body = _ask(world, "Parlez-moi de la pyramide de Khéphren", "fr").json()
    question = body["question"]
    assert (question["intent"], question["query"]) == ("overview", "Tell me about the Pyramid of Khafre.")
    english = _ask(world, "Tell me about the Pyramid of Khafre.", None).json()
    assert body["answer"] == english["answer"]
    assert body["answer"]["status"] != "answered"
    assert not any(claim["kind"] == "source_statement" for claim in body["answer"]["claims"])
