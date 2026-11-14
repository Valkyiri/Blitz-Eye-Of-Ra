"""The page with questions in four languages (tourism product T2): ``static/app.js`` runs unmodified under
Node.js (``tests/js/page_harness.js``) against answers the SYNTHETIC service gave to questions sent with their
language. Asserted: a question is sent with the page's language (never in English), how the question was read
is shown in the page's language with the English form marked as English, a question that was not understood or
asked two things shows that and nothing else, the answer's statements stay the service's English quotations,
and changing language redraws the reading without asking the service again. Skipped without Node.js."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from typing import Any

import pytest

from eye_of_ra.adapters.locale_files import read_catalogs
from eye_of_ra.domain.locales import Catalog
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import web_ui
from tests import fakes
from tests.api_world import build_world, image_part
from tests.conftest import REPO_ROOT

NODE = shutil.which("node")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(NODE is None, reason="Node.js is not installed: the page script cannot be executed"),
]
HARNESS = REPO_ROOT / "tests" / "js" / "page_harness.js"
SPHINX = "lm_great_sphinx"
PHOTO = {"name": "IMG_0002.jpg", "type": "image/jpeg", "size": 2048}
CHOOSE = ["choose", PHOTO]
MARKUP = '<img src=x onerror="alert(1)">'
FR_BUILT = "Quand a-t-il été construit ?"
FR_FRIDAY = "Est-il ouvert le vendredi ?"
AR_WHY = "لماذا ليس له أنف؟"
ES_TWO = "¿Cuándo y quién lo construyó?"


@pytest.fixture(scope="module")
def catalogs() -> dict[str, Catalog]:
    return {locale.value: catalog for locale, catalog in read_catalogs(web_ui.LOCALES_DIR).items()}


LANGUAGE_NAMES = {"fr": "français", "es": "español", "ar": "العربية"}
"""Each language's own name, as Intl.DisplayNames writes it (the notices name the question's language)."""


def _text(catalog: Catalog, key: str) -> str:
    message = catalog.messages[key]
    assert isinstance(message, str)
    return message.replace("{language}", LANGUAGE_NAMES[catalog.locale.value])


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> dict[str, Any]:
    tmp_path = tmp_path_factory.mktemp("page-questions")
    world = build_world(tmp_path, registry)
    known = fakes.landmark_jpeg(SPHINX, 61)

    def post(path: str, question: str | None = None, locale: str | None = None) -> dict[str, Any]:
        data = {
            key: value for key, value in (("question", question), ("locale", locale)) if value is not None
        }
        response = world.client.post(path, files=image_part(known), data=data)
        assert response.status_code == 200
        return {"status": 200, "body": response.json()}

    base = {
        "/v1/limits": {"status": 200, "body": world.client.get("/v1/limits").json()},
        "/v1/version": {"status": 200, "body": world.client.get("/v1/version").json()},
        "/v1/landmarks": {"status": 200, "body": world.client.get("/v1/landmarks").json()},
        "/v1/identify": post("/v1/identify"),
    }
    built_fr = post("/v1/ask", FR_BUILT, "fr")
    friday_fr = post("/v1/ask", FR_FRIDAY, "fr")
    why_ar = post("/v1/ask", AR_WHY, "ar")
    two_es = post("/v1/ask", ES_TWO, "es")
    english_fr = post("/v1/ask", "Who built it?", "fr")
    built_en = post("/v1/ask", "When was it built?")
    stranger = fakes.distractor_jpeg(3)
    named_question = "En quelle année le Grand Sphinx de Gizeh a-t-il été construit ?"
    unknown_named = world.client.post(
        "/v1/ask", files=image_part(stranger), data={"question": named_question, "locale": "fr"}
    )
    unknown_refused = world.client.post(
        "/v1/ask", files=image_part(stranger), data={"question": "Pourquoi ?", "locale": "fr"}
    )
    unknown_identify = world.client.post("/v1/identify", files=image_part(stranger))
    assert {unknown_named.status_code, unknown_refused.status_code, unknown_identify.status_code} == {200}
    # A reading that still carries the English form and a landmark for an unknown photograph (an older or
    # faulty service): the page itself must not show it (SYNTHETIC, edited response).
    leaky = copy.deepcopy(unknown_named.json())
    leaky["question"]["query"] = "When was the Great Sphinx of Giza built?"
    leaky["question"]["mentioned_landmark_ids"] = [SPHINX]
    hostile = copy.deepcopy(built_fr)
    hostile["body"]["question"]["query"] = MARKUP
    hostile["body"]["question"]["intent"] = MARKUP
    hostile["body"]["question"]["weekdays"] = [MARKUP, 99]
    scenarios: list[dict[str, Any]] = [
        {
            "name": "fr-built",
            "search": "?lang=fr",
            "routes": {**base, "/v1/ask": built_fr},
            "steps": [CHOOSE, ["identify"], ["ask", FR_BUILT]],
        },
        {
            "name": "fr-friday-switch",
            "search": "?lang=fr",
            "routes": {**base, "/v1/ask": friday_fr},
            "steps": [CHOOSE, ["identify"], ["ask", FR_FRIDAY], ["snapshot", "fr"], ["language", "ar"]],
        },
        {
            "name": "ar-why",
            "search": "?lang=ar",
            "routes": {**base, "/v1/ask": why_ar},
            "steps": [CHOOSE, ["identify"], ["ask", AR_WHY]],
        },
        {
            "name": "es-two",
            "search": "?lang=es",
            "routes": {**base, "/v1/ask": two_es},
            "steps": [CHOOSE, ["identify"], ["ask", ES_TWO]],
        },
        {
            "name": "fr-english",
            "search": "?lang=fr",
            "routes": {**base, "/v1/ask": english_fr},
            "steps": [CHOOSE, ["identify"], ["ask", "Who built it?"]],
        },
        {
            "name": "fr-chip",
            "search": "?lang=fr",
            "routes": {**base, "/v1/ask": built_fr},
            "steps": [CHOOSE, ["identify"], ["chip", 1]],
        },
        {
            "name": "en-built",
            "routes": {**base, "/v1/ask": built_en},
            "steps": [CHOOSE, ["identify"], ["ask", "When was it built?"]],
        },
        {
            "name": "fr-switch-during-question",
            "search": "?lang=fr",
            "routes": {**base, "/v1/ask": {**built_fr, "hold": "question"}},
            "steps": [
                CHOOSE,
                ["identify"],
                ["ask", FR_BUILT],
                ["language", "ar"],
                ["snapshot", "switched"],
                ["release", "question"],
            ],
        },
        {
            "name": "fr-unknown-named",
            "search": "?lang=fr",
            "routes": {
                **base,
                "/v1/identify": {"status": 200, "body": unknown_identify.json()},
                "/v1/ask": {"status": 200, "body": unknown_named.json()},
            },
            "steps": [CHOOSE, ["identify"], ["ask", named_question]],
        },
        {
            "name": "fr-unknown-leaky",
            "search": "?lang=fr",
            "routes": {
                **base,
                "/v1/identify": {"status": 200, "body": unknown_identify.json()},
                "/v1/ask": {"status": 200, "body": leaky},
            },
            "steps": [CHOOSE, ["identify"], ["ask", named_question]],
        },
        {
            "name": "fr-unknown-refused",
            "search": "?lang=fr",
            "routes": {
                **base,
                "/v1/identify": {"status": 200, "body": unknown_identify.json()},
                "/v1/ask": {"status": 200, "body": unknown_refused.json()},
            },
            "steps": [CHOOSE, ["identify"], ["ask", "Pourquoi ?"]],
        },
        {
            "name": "fr-hostile",
            "search": "?lang=fr",
            "routes": {**base, "/v1/ask": hostile},
            "steps": [CHOOSE, ["identify"], ["ask", FR_BUILT]],
        },
    ]
    spec = {
        "script": str(web_ui.STATIC_DIR / "app.js"),
        "html": str(web_ui.STATIC_DIR / web_ui.INDEX_FILE),
        "locales": str(web_ui.LOCALES_DIR),
        "scenarios": scenarios,
    }
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    assert NODE is not None
    completed = subprocess.run(
        [NODE, str(HARNESS), str(spec_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    found: dict[str, Any] = {report["name"]: report for report in json.loads(completed.stdout)}
    for report in found.values():
        assert report["error"] is None, (report["name"], report["error"])
    found["_bodies"] = {"built_fr": built_fr["body"], "built_en": built_en["body"]}
    return found


def _end(reports: dict[str, Any], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


def test_a_question_is_sent_with_the_language_of_the_page(reports: dict[str, Any]) -> None:
    sent = _end(reports, "fr-built")["requests"][-1]
    assert (sent["address"], sent["question"], sent["fields"]) == (
        "/v1/ask",
        FR_BUILT,
        ["image", "question", "locale"],
    )
    english = _end(reports, "en-built")["requests"][-1]
    assert english["fields"] == ["image", "question"], "English sends no locale, as before T2"
    chip = _end(reports, "fr-chip")["requests"][-1]
    assert chip["fields"] == ["image", "question", "locale"] and chip["question"] != "When was it built?"


def test_the_reading_is_shown_in_the_page_language_with_the_english_form_marked(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _end(reports, "fr-built")
    fr = catalogs["fr"]
    callouts = state["answer"]["callouts"]
    reading = next(item for item in callouts if item.startswith(_text(fr, "question.understood_title")))
    assert _text(fr, "question.intent_build_date") in reading and _text(fr, "question.draft") in reading
    assert "When was it built?" in state["language"]["english"], "the English form is marked as English"
    assert "When was it built?" in state["language"]["isolated"]
    assert ["fr", None] in state["language"]["directions"], "the visitor's question is marked French"
    # the statements are the service's English quotations, exactly as the English answer gives them
    english = reports["_bodies"]["built_en"]["answer"]
    assert [claim["text"] for claim in state["answer"]["claims"]] == [
        claim["text"] for claim in _end(reports, "en-built")["answer"]["claims"]
    ]
    assert english["sentences"] == reports["_bodies"]["built_fr"]["answer"]["sentences"]


def test_a_question_not_understood_or_asking_two_things_says_so_and_nothing_else(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    for name, code, title, text in (
        ("ar-why", "ar", "question.not_understood_title", "question.not_understood_text"),
        ("es-two", "es", "question.ambiguous_title", "question.ambiguous_text"),
    ):
        answer = _end(reports, name)["answer"]
        catalog = catalogs[code]
        assert answer["claims"] == [], name
        expected = _text(catalog, title) + " " + _text(catalog, text)
        assert expected in answer["callouts"], (name, answer["callouts"])
        assert not any(item.startswith(_text(catalog, "answer.none_title")) for item in answer["callouts"]), (
            name
        )
        assert _end(reports, name)["evidence"]["text"] == []


def test_a_question_in_english_is_said_to_be_read_as_english(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _end(reports, "fr-english")
    fr = catalogs["fr"]
    assert (
        f"{_text(fr, 'question.understood_title')} {_text(fr, 'question.english')}"
        in state["answer"]["callouts"]
    )
    assert ["en", None] in state["language"]["directions"]


def test_changing_language_redraws_the_reading_without_asking_again(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    before, after = _end(reports, "fr-friday-switch", "fr"), _end(reports, "fr-friday-switch")
    assert "vendredi" in " ".join(before["answer"]["callouts"])
    arabic = " ".join(after["answer"]["callouts"])
    assert _text(catalogs["ar"], "question.intent_opening_status") in arabic and "الجمعة" in arabic
    assert "vendredi" not in arabic and _text(catalogs["fr"], "question.understood_title") not in arabic
    v1 = [r for r in after["requests"] if r["address"].startswith("/v1/")]
    assert v1 == [r for r in before["requests"] if r["address"].startswith("/v1/")]
    assert [c["text"] for c in after["answer"]["claims"]] == [c["text"] for c in before["answer"]["claims"]]


def test_english_shows_no_reading(reports: dict[str, Any], catalogs: dict[str, Catalog]) -> None:
    callouts = _end(reports, "en-built")["answer"]["callouts"]
    assert not any(item.startswith(_text(catalogs["en"], "question.understood_title")) for item in callouts)


def test_a_hostile_reading_stays_text(reports: dict[str, Any]) -> None:
    state = _end(reports, "fr-hostile")
    assert state["forbidden"] == []
    assert any(MARKUP in item for item in state["answer"]["callouts"])
    assert MARKUP in state["language"]["english"]


def test_a_language_change_during_a_question_keeps_the_language_it_was_asked_in(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    switched = _end(reports, "fr-switch-during-question", "switched")
    assert switched["answer"]["loading"] and switched["answer"]["body"] is None
    sent = [r for r in switched["requests"] if r["address"] == "/v1/ask"][-1]
    assert (sent["question"], sent["fields"]) == (FR_BUILT, ["image", "question", "locale"])
    done = _end(reports, "fr-switch-during-question")
    assert done["language"]["lang"] == "ar"
    assert ["fr", None] in done["language"]["directions"], "the question stays marked French"
    callouts = " ".join(done["answer"]["callouts"])
    assert _text(catalogs["ar"], "question.understood_title") in callouts
    assert _text(catalogs["fr"], "question.understood_title") not in callouts


def test_for_an_unknown_photograph_the_page_names_nothing_and_gives_the_unknown_reason(
    reports: dict[str, Any], catalogs: dict[str, Catalog], registry: LandmarkRegistry
) -> None:
    fr = catalogs["fr"]
    for name in ("fr-unknown-named", "fr-unknown-refused", "fr-unknown-leaky"):
        state = _end(reports, name)
        assert state["result"]["heading"] == _text(fr, "result.unknown"), name
        callouts = " ".join(state["answer"]["callouts"])
        assert _text(fr, "answer.unknown_photo") in callouts, name
        assert _text(fr, "question.searched").split("{")[0] not in callouts, name
        shown = (state["answer"]["everything"] or "") + (state["result"]["body"] or "")
        assert not [item.name_en for item in registry.landmarks if item.name_en in shown], name


def test_after_a_switch_the_notices_name_the_language_the_question_was_read_in(
    reports: dict[str, Any],
) -> None:
    arabic = " ".join(_end(reports, "fr-friday-switch")["answer"]["callouts"])
    assert "الفرنسية" in arabic, "the draft notice names French, the language of the question"
    french = " ".join(_end(reports, "fr-friday-switch", "fr")["answer"]["callouts"])
    assert "français" in french
