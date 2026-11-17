"""The page in four languages (tourism product T1): ``static/app.js`` runs unmodified under Node.js in the
stand-in for the browser (``tests/js/page_harness.js``), with the translation catalogs the server ships and
against responses the SYNTHETIC service produced. What is asserted:

* every language opens in its own words and direction, taken from its catalog and from nowhere else;
* the language never changes what the service decided: the same request is sent, the same landmark is named
  (in that language), and the same score, evidence ids, citation labels and English sentences are shown;
* an unknown photograph is never given a name, in any language;
* switching language redraws what is shown, leaves no text of the previous language and asks the service
  nothing;
* errors are worded by their code in every language; English keeps the service's own sentence;
* the language comes from the address, then from the browser, and anything else falls back to English;
* a catalog that cannot be loaded falls back to English and says so; with no catalog at all the page shows
  its English notice and sends nothing;
* text in another direction is marked with its language and direction or isolated (``<bdi>``); hostile text
  stays text in Arabic too.

Skipped where Node.js is not installed (it is on the CI image). Layout and rendering are not covered here: the
browser check is recorded in reports/product_t1_multilingual_foundation.md.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from typing import Any

import pytest

from eye_of_ra.adapters.locale_files import LANDMARK_NAMES_FILE, read_catalogs, read_landmark_names
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.locales import Catalog, Locale
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import web_ui
from eye_of_ra.interfaces.api import create_app
from eye_of_ra.interfaces.composition import PipelineUnavailableError
from tests import fakes
from tests.api_world import build_world, image_part
from tests.conftest import REPO_ROOT

NODE = shutil.which("node")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(NODE is None, reason="Node.js is not installed: the page script cannot be executed"),
]
HARNESS = REPO_ROOT / "tests" / "js" / "page_harness.js"
LOCALES = ("en", "fr", "es", "ar")
SPHINX = "lm_great_sphinx"
QUESTION = "When was it built?"
DATED = "2024-05-01"
MARKUP = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
PHOTO = {"name": "IMG_0001.jpg", "type": "image/jpeg", "size": 1234}
CHOOSE = ["choose", PHOTO]
NEW_CODE = "brand_new_code"
ARABIC_QUESTION = "\u0645\u0627 \u0647\u0630\u0627\u061f"  # "what is this?", typed by a visitor
ENGLISH_RESULTS = (
    "single source",
    "not assessed",
    "corroborated",
    "unsupported",
    "disputed",
    "passed",
    "failed",
)
# CLDR plural category of the number 4, the number of landmarks the synthetic service supports.
FOUR = {"en": "other", "fr": "other", "es": "other", "ar": "few"}
# ar-EG writes numbers in Arabic-Indic digits with the Arabic decimal separator (catalog: intl_locale).
ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
WESTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")
DATES = {"en": DATED, "fr": "1 mai 2024", "es": "1 de mayo de 2024", "ar": "١ مايو ٢٠٢٤"}
RESOLUTION = {
    # scenario: (address, browser languages, the language the page opens in)
    "lang-unsupported": ("?lang=de", ["en-GB", "en"], "en"),
    "lang-hostile": ("?lang=%3Cscript%3Ealert(1)%3C%2Fscript%3E", ["en-GB"], "en"),
    "lang-prototype": ("?lang=__proto__", ["en-GB"], "en"),
    "lang-capitals": ("?lang=AR", ["en-GB"], "ar"),
    "lang-region": ("?lang=es-MX", ["en-GB"], "es"),
    "browser-french": ("", ["fr-CA", "en"], "fr"),
    "browser-later-choice": ("", ["de-DE", "es-419"], "es"),
    "address-wins": ("?lang=ar", ["fr-FR"], "ar"),
    "unsupported-address-then-browser": ("?lang=zz", ["fr-FR"], "fr"),
    "nothing-supported": ("", ["ja-JP"], "en"),
}


def _ok(body: Any) -> dict[str, Any]:
    return {"status": 200, "body": body}


@pytest.fixture(scope="module")
def catalogs() -> dict[str, Catalog]:
    return {locale.value: catalog for locale, catalog in read_catalogs(web_ui.LOCALES_DIR).items()}


@pytest.fixture(scope="module")
def reports(
    tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry, catalogs: dict[str, Catalog]
) -> dict[str, Any]:
    """Every scenario in one Node.js process; each test reads the report of its scenario."""
    tmp_path = tmp_path_factory.mktemp("page-locales")
    world = build_world(tmp_path, registry)
    client = world.client
    known, stranger = fakes.landmark_jpeg(SPHINX, 61), fakes.distractor_jpeg(3)

    def post(path: str, payload: bytes, question: str | None = None) -> dict[str, Any]:
        response = client.post(
            path, files=image_part(payload), data={"question": question} if question else {}
        )
        return {"status": response.status_code, "body": response.json()}

    def unavailable() -> SlicePipeline:
        raise PipelineUnavailableError("missing slice artifacts")

    from fastapi.testclient import TestClient  # noqa: PLC0415 - only this fixture needs a second client

    refused_service = TestClient(create_app(unavailable, Settings(_env_file=None))).get("/v1/version")
    base: dict[str, dict[str, Any]] = {
        "/v1/limits": _ok(client.get("/v1/limits").json()),
        "/v1/version": _ok(client.get("/v1/version").json()),
        "/v1/landmarks": _ok(client.get("/v1/landmarks").json()),
    }
    identified = post("/v1/identify", known)
    answered = post("/v1/ask", known, QUESTION)
    overview = post("/v1/ask", known)
    unknown = post("/v1/identify", stranger)
    unknown_asked = post("/v1/ask", stranger, "What is this?")
    refused_question = post("/v1/ask", known, "x" * 900)
    refused_image = post("/v1/identify", b"not a photograph")
    assert [r["status"] for r in (identified, answered, unknown, refused_question, refused_image)] == [
        200,
        200,
        200,
        422,
        400,
    ]
    assert answered["body"]["answer"]["claims"], "the synthetic answer has statements to show"

    # A dated statement, to see the date written in each language (SYNTHETIC: the date is set here).
    dated = copy.deepcopy(answered)
    dated["body"]["answer"]["claims"][0].update(as_of=DATED, time_sensitive=False)
    # Errors the synthetic service does not produce on demand, in the service's error shape.
    overloaded = {
        "status": 503,
        "body": {**refused_image["body"], "code": "overloaded", "detail": "The service is busy."},
    }
    novel = {"status": 400, "body": {**refused_image["body"], "code": NEW_CODE, "detail": "Something new."}}

    hostile_catalogue = copy.deepcopy(base["/v1/landmarks"])
    for item in hostile_catalogue["body"]["landmarks"]:
        item["name_ar"] = MARKUP
        item["site"]["name_ar"] = MARKUP
        item["region"]["name_ar"] = MARKUP
    hostile = copy.deepcopy(answered)
    body = hostile["body"]
    for item in body["visual_evidence"]:
        item.update(
            attribution_text=MARKUP, license=MARKUP, view_type=MARKUP, source_url="javascript:alert(1)"
        )
    for item in body["text_evidence"]:
        item.update(text=f"{MARKUP} {item['text']}", attribution_text=MARKUP, section=MARKUP)
    body["answer"]["sentences"] = [f"{sentence} {MARKUP}" for sentence in body["answer"]["sentences"]]
    body["answer"]["notices"] = [{"code": "x", "text": MARKUP}]
    for claim in body["answer"]["claims"]:
        claim["kind"] = MARKUP
        if claim["verification"]:
            claim["verification"]["reason"] = MARKUP

    french_catalog = json.loads((web_ui.LOCALES_DIR / "fr.json").read_text(encoding="utf-8"))
    spanish_catalog = json.loads((web_ui.LOCALES_DIR / "es.json").read_text(encoding="utf-8"))
    # A score just below the threshold, where rounding decides what is printed (SYNTHETIC values).
    near = copy.deepcopy(unknown)
    near["body"]["versions"]["threshold"] = 0.6
    near["body"]["decision"]["hypotheses"][0]["score"] = 0.59995
    missing = {"status": 404, "body": {"code": "not_found", "detail": "No such asset."}}
    answering = {**base, "/v1/identify": identified, "/v1/ask": dated}
    scenarios: list[dict[str, Any]] = []
    for code in LOCALES:
        scenarios += [
            {
                "name": f"known-{code}",
                "search": f"?lang={code}",
                "routes": answering,
                "steps": [
                    ["snapshot", "opened"],
                    CHOOSE,
                    ["identify"],
                    ["snapshot", "identified"],
                    ["ask", QUESTION],
                    ["snapshot", "answered"],
                    ["cite", "T1"],
                ],
            },
            {
                "name": f"unknown-{code}",
                "search": f"?lang={code}",
                "routes": {**base, "/v1/identify": unknown, "/v1/ask": unknown_asked},
                "steps": [CHOOSE, ["identify"], ["snapshot", "identified"], ["ask", "What is this?"]],
            },
        ]
    big = {"name": "big.jpg", "type": "image/jpeg", "size": world.settings.max_image_bytes + 1}
    scenarios += [
        {
            "name": "switch",
            "routes": answering,
            "steps": [
                CHOOSE,
                ["identify"],
                ["ask", QUESTION],
                ["cite", "T1"],
                ["snapshot", "en"],
                ["language", "ar"],
                ["snapshot", "ar"],
                ["language", "fr"],
                ["snapshot", "fr"],
                ["language", "es"],
                ["language", "en"],
                ["snapshot", "back"],
            ],
        },
        {
            "name": "switch-unknown",
            "routes": {**base, "/v1/identify": unknown},
            "steps": [
                CHOOSE,
                ["identify"],
                ["snapshot", "en"],
                ["language", "ar"],
                ["snapshot", "ar"],
                ["language", "en"],
            ],
        },
        {
            "name": "refused-image",
            "search": "?lang=fr",
            "routes": {**base, "/v1/identify": refused_image},
            "steps": [
                CHOOSE,
                ["identify"],
                ["snapshot", "fr"],
                ["language", "en"],
                ["snapshot", "en"],
                ["language", "ar"],
            ],
        },
        {
            "name": "overloaded-es",
            "search": "?lang=es",
            "routes": {**base, "/v1/identify": overloaded},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "network-ar",
            "search": "?lang=ar",
            "routes": {**base, "/v1/identify": {"unreachable": True}},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "new-code",
            "search": "?lang=ar",
            "routes": {**base, "/v1/identify": novel},
            "steps": [CHOOSE, ["identify"], ["snapshot", "ar"], ["language", "en"]],
        },
        {
            "name": "refused-question-ar",
            "search": "?lang=ar",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": refused_question},
            "steps": [CHOOSE, ["identify"], ["ask", "a question the service refuses"]],
        },
        {
            "name": "unavailable-fr",
            "search": "?lang=fr",
            "routes": {
                "/v1/limits": base["/v1/limits"],
                "/v1/version": {"status": 503, "body": refused_service.json()},
                "/v1/landmarks": {"status": 503, "body": refused_service.json()},
            },
            "steps": [CHOOSE],
        },
        {
            "name": "file-refused",
            "search": "?lang=ar",
            "routes": base,
            "steps": [["choose", big], ["snapshot", "ar"], ["language", "en"]],
        },
        {
            "name": "chips-ar",
            "search": "?lang=ar",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": overview},
            "steps": [CHOOSE, ["chip", 1]],
        },
        {
            "name": "hostile-ar",
            "search": "?lang=ar",
            "routes": {
                **base,
                "/v1/landmarks": hostile_catalogue,
                "/v1/identify": hostile,
                "/v1/ask": hostile,
            },
            "steps": [
                ["choose", {**PHOTO, "name": f"holiday {MARKUP}.jpg"}],
                ["identify"],
                ["ask", MARKUP],
                ["cite", "V1"],
            ],
        },
        {
            "name": "catalog-missing",
            "search": "?lang=fr",
            "routes": {**base, "/static/locales/fr.json": missing},
            "steps": [["snapshot", "opened"], ["language", "es"]],
        },
        {
            "name": "catalog-of-another-language",
            "search": "?lang=ar",
            "routes": {**base, "/static/locales/ar.json": _ok(french_catalog)},
            "steps": [],
        },
        {
            "name": "no-catalogs",
            "search": "?lang=ar",
            "no_locales": True,
            "routes": {**base, "/v1/identify": identified},
            "steps": [CHOOSE, ["identify"]],
        },
        # ----- review of T1: texts before the service answers, requests in flight, races, rounding -----
        {
            "name": "limits-unavailable-es",
            "search": "?lang=es",
            "routes": {**base, "/v1/limits": {"status": 503, "body": refused_service.json()}},
            "steps": [],
        },
        {
            "name": "service-in-flight-ar",
            "search": "?lang=ar",
            "routes": {
                **base,
                "/v1/version": {**base["/v1/version"], "hold": "version"},
                "/v1/landmarks": {**base["/v1/landmarks"], "hold": "landmarks"},
            },
            "steps": [],
        },
        {
            "name": "language-during-a-question",
            "routes": answering,
            "steps": [
                CHOOSE,
                ["identify"],
                ["ask", QUESTION],
                ["route", "/v1/ask", {**dated, "hold": "ask"}],
                ["ask", "Who built it?"],
                ["language", "ar"],
                ["snapshot", "switched"],
                ["release", "ask"],
            ],
        },
        {
            "name": "out-of-order-catalogs",
            "routes": {
                **base,
                "/static/locales/fr.json": {**_ok(french_catalog), "hold": "fr"},
                "/static/locales/es.json": {**_ok(spanish_catalog), "hold": "es"},
            },
            "steps": [
                ["language", "fr"],
                ["language", "es"],
                ["language", "ar"],
                ["snapshot", "ar"],
                ["release", "es"],
                ["release", "fr"],
            ],
        },
        {
            "name": "language-during-start",
            "search": "?lang=fr",
            "routes": {**base, "/static/locales/fr.json": {**_ok(french_catalog), "hold": "fr"}},
            "steps": [["language", "ar"], ["snapshot", "ar"], ["release", "fr"]],
        },
        {
            "name": "near-threshold-en",
            "routes": {**base, "/v1/identify": near},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "near-threshold-ar",
            "search": "?lang=ar",
            "routes": {**base, "/v1/identify": near},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "names-unavailable-fr",
            "search": "?lang=fr",
            "routes": {**base, "/static/locales/landmarks.json": missing, "/v1/identify": identified},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "arabic-question",
            "search": "?lang=ar",
            "routes": answering,
            "steps": [CHOOSE, ["identify"], ["ask", ARABIC_QUESTION]],
        },
    ]
    scenarios += [
        {"name": name, "search": search, "languages": languages, "routes": base, "steps": []}
        for name, (search, languages, _expected) in RESOLUTION.items()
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
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    found: dict[str, Any] = {report["name"]: report for report in json.loads(completed.stdout)}
    assert set(found) == {scenario["name"] for scenario in scenarios}
    for report in found.values():
        assert report["error"] is None, (report["name"], report["error"])
    found["_landmarks"] = {item["id"]: item for item in base["/v1/landmarks"]["body"]["landmarks"]}
    found["_answered"] = answered["body"]
    found["_unknown_asked"] = unknown_asked["body"]
    found["_codes"] = {
        "image": refused_image["body"]["code"],
        "image_detail": refused_image["body"]["detail"],
        "question": refused_question["body"]["code"],
        "unavailable": refused_service.json()["code"],
    }
    return found


def _at(reports: dict[str, Any], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


def _fill(text: str, locale: str, **values: object) -> str:
    """A catalog text with its placeholders filled as the page writes numbers in ``locale``."""
    for name, value in values.items():
        written = (
            str(value).translate(ARABIC_DIGITS) if locale == "ar" and isinstance(value, int) else str(value)
        )
        text = text.replace(f"{{{name}}}", written)
    return text


def _text(catalog: Catalog, key: str, category: str = "other") -> str:
    message = catalog.messages[key]
    return message if isinstance(message, str) else message[category]


def _number(text: str) -> float:
    return float(text.translate(WESTERN).replace(",", "."))


def _service_calls(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [request for request in state["requests"] if request["address"].startswith("/v1/")]


def _sent(state: dict[str, Any]) -> list[tuple[Any, ...]]:
    """What the page sent the service: address, image name and size, and the question. The language of a
    question (the ``locale`` field, tourism product T2) is checked apart: the only field that differs."""
    return [
        (r["address"], r.get("image_name"), r.get("image_bytes"), r.get("question"))
        for r in _service_calls(state)
        if r["method"] == "POST"
    ]


def _fields(state: dict[str, Any]) -> list[list[str]]:
    return [r.get("fields") or [] for r in _service_calls(state) if r["method"] == "POST"]


def _shown_name(reports: dict[str, Any], code: str, identifier: str) -> str:
    landmark = reports["_landmarks"][identifier]
    if code == "ar":
        return str(landmark["name_ar"])
    if code in {"fr", "es"}:
        return read_landmark_names(web_ui.LOCALES_DIR / LANDMARK_NAMES_FILE).names[identifier][code]
    return str(landmark["name_en"])


def _every_name(reports: dict[str, Any]) -> set[str]:
    return {
        _shown_name(reports, code, identifier) for code in LOCALES for identifier in reports["_landmarks"]
    }


# ----- every language opens in its own words ---------------------------------------------------------------


def test_every_language_opens_in_its_own_words_and_direction(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    for code in LOCALES:
        catalog = catalogs[code]
        opened = _at(reports, f"known-{code}", "opened")
        language = opened["language"]
        assert (language["lang"], language["dir"], language["selected"]) == (
            code,
            "rtl" if code == "ar" else "ltr",
            code,
        )
        assert language["title"] == catalog.messages["page.title"]
        assert language["description"] == catalog.messages["page.description"]
        # every static text and every translated attribute is the catalog's, and none is left out
        assert len(language["translated"]) >= 45
        for key, text in language["translated"].items():
            assert text == catalog.messages[key.split(":", 1)[1] if key.startswith("@") else key], (code, key)
        assert language["draft"] == (None if code == "en" else catalog.messages["language.draft"])
        assert language["statuses_note"] is (code != "en")
        # the placeholders are in the language from the start (review of T1)
        assert language["placeholders"][:3] == [
            catalog.messages["result.placeholder"],
            catalog.messages["answer.placeholder"],
            catalog.messages["evidence.placeholder"],
        ]
        # the research notice stays in English, word for word; a draft translation is shown beside it
        assert language["notice"] == catalogs["en"].messages["notice.text"]
        assert language["notice_translations"] == (
            [] if code == "en" else [catalog.messages["notice.text"]] * 2
        )
        assert language["measured"] == _fill(
            _text(catalog, "about.measured"),
            code,
            rejected=16,
            known=91,
            accepted=31,
            lookalikes=124,
            far_accepted=0,
            far=143,
        )
        assert opened["service"] == {
            "state": "ready",
            "text": _fill(_text(catalog, "service.ready", FOUR[code]), code, count=4),
        }
        assert opened["forbidden"] == [] and language["history"] == []
        fetched = [request["address"] for request in opened["requests"]]
        texts = ["/static/locales/en.json"] + ([] if code == "en" else [f"/static/locales/{code}.json"])
        names = ["/static/locales/landmarks.json"] if code in {"fr", "es"} else []
        assert fetched == [*texts, *names, "/v1/limits", "/v1/version", "/v1/landmarks"]


def test_english_shows_no_isolation_marks_and_no_translation_notice(reports: dict[str, Any]) -> None:
    for at in ("opened", "identified", "answered", "end"):
        state = _at(reports, "known-en", at)
        assert state["language"]["isolated"] == [], at
        assert not any("Answers in English" in callout for callout in state["answer"]["callouts"])


# ----- the language never changes what the service decided ------------------------------------------------


def test_the_language_never_changes_the_request_the_landmark_the_score_or_the_evidence(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    for at in ("identified", "answered"):
        reference = _at(reports, "known-en", at)
        assert reference["scores"]
        for code in LOCALES:
            state = _at(reports, f"known-{code}", at)
            assert _sent(state) == _sent(reference), (code, at)  # the model's input does not change
            # a question is sent with its language outside English; a photograph alone never is
            expected = [
                [*fields, "locale"] if code != "en" and "question" in fields else fields
                for fields in _fields(reference)
            ]
            assert _fields(state) == expected, (code, at)
            assert [_number(score) for score in state["scores"]] == [
                _number(score) for score in reference["scores"]
            ], (code, at)
            assert state["styles"] == reference["styles"], "the meter is drawn from the same numbers"
            result = state["result"]
            assert result["heading"] == _shown_name(reports, code, SPHINX)
            assert result["pills"] == [catalogs[code].messages["result.identified"]]
            for kind in ("visual", "text"):
                cards, expected = state["evidence"][kind], reference["evidence"][kind]
                assert [card["id"] for card in cards] == [card["id"] for card in expected], (code, kind)
                assert [card["image"] for card in cards] == [card["image"] for card in expected]
                assert [card["links"] for card in cards] == [card["links"] for card in expected]
    served = reports["_answered"]["answer"]
    labels = {citation["label"] for citation in served["citations"]}
    reference = _at(reports, "known-en", "answered")["answer"]
    for code in LOCALES:
        answer = _at(reports, f"known-{code}", "answered")["answer"]
        assert answer["pills"] == [catalogs[code].messages[f"answer.status_{served['status']}"]]
        assert len(answer["claims"]) == len(served["sentences"])
        for claim, expected in zip(answer["claims"], reference["claims"], strict=True):
            # the statements are the English sentences of the sources, never translated
            assert claim["text"] == expected["text"] and claim["cites"] == expected["cites"]
            assert set(claim["cites"]) <= labels and len(claim["checks"]) == 6
        assert any(DATES[code] in tag for tag in answer["claims"][0]["tags"]), (
            code,
            answer["claims"][0]["tags"],
        )
        assert _at(reports, f"known-{code}")["highlighted"] == ["evidence-T1"]
        if code != "en":
            english_note = catalogs[code].messages["answer.english_title"]
            assert any(callout.startswith(english_note) for callout in answer["callouts"]), code


def test_a_score_is_written_in_the_digits_of_the_language(reports: dict[str, Any]) -> None:
    english = _at(reports, "known-en", "identified")["scores"][0]
    arabic = _at(reports, "known-ar", "identified")["scores"][0]
    french = _at(reports, "known-fr", "identified")["scores"][0]
    assert english.isascii() and "." in english
    assert set(arabic) <= set("٠١٢٣٤٥٦٧٨٩٫") and "٫" in arabic
    assert french == english.replace(".", ",")


def test_an_unknown_photograph_is_never_given_a_name_in_any_language(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    names = _every_name(reports)
    status = reports["_unknown_asked"]["answer"]["status"]
    for code in LOCALES:
        messages = catalogs[code].messages
        for at in ("identified", "end"):
            state = _at(reports, f"unknown-{code}", at)
            result = state["result"]
            assert result["heading"] == messages["result.unknown"]
            assert result["pills"] == [messages["result.not_identified"]]
            for name in names:
                assert name not in result["body"], (code, at, name)
            assert len(result["details"]) == 1, "the candidates are only in the collapsed block"
            assert state["evidence"]["visual"] == [] and state["evidence"]["text"] == []
            assert state["evidence"]["placeholder"] == messages["evidence.none_unknown"]
        answer = _at(reports, f"unknown-{code}")["answer"]
        assert answer["pills"] == [messages[f"answer.status_{status}"]] and answer["claims"] == []
        assert messages["answer.unknown_photo"] in answer["body"]
        for name in names:
            assert name not in answer["body"], (code, name)


# ----- switching language ---------------------------------------------------------------------------------


def test_switching_language_redraws_everything_and_asks_the_service_nothing(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    english, arabic, french, back = (_at(reports, "switch", at) for at in ("en", "ar", "fr", "back"))
    for part in (
        "result",
        "answer",
        "evidence",
        "service",
        "upload",
        "coverage",
        "versions",
        "links",
        "images",
    ):
        assert back[part] == english[part], part
    for part in ("highlighted", "styles", "scores", "forbidden"):
        assert back[part] == english[part], part
    for key in (
        "lang",
        "dir",
        "title",
        "draft",
        "statuses_note",
        "measured",
        "translated",
        "english",
        "isolated",
    ):
        assert back["language"][key] == english["language"][key], key
    assert _service_calls(arabic) == _service_calls(french) == _service_calls(back) == _service_calls(english)
    assert back["language"]["history"] == ["/?lang=ar", "/?lang=fr", "/?lang=es", "/?lang=en"]
    assert english["highlighted"] == arabic["highlighted"] == ["evidence-T1"]
    for code, state in (("ar", arabic), ("fr", french)):
        messages = catalogs[code].messages
        assert (state["language"]["lang"], state["language"]["dir"]) == (
            code,
            "rtl" if code == "ar" else "ltr",
        )
        for key, text in state["language"]["translated"].items():
            assert text == messages[key.split(":", 1)[1] if key.startswith("@") else key], (code, key)
        assert state["result"]["heading"] == _shown_name(reports, code, SPHINX)
        assert state["service"]["text"] == _fill(
            _text(catalogs[code], "service.ready", FOUR[code]), code, count=4
        )
        shown = " ".join(
            [state["result"]["everything"], state["answer"]["everything"], state["upload"]["hint"]]
            + [card["text"] for card in state["evidence"]["visual"] + state["evidence"]["text"]]
        )
        # nothing of the English page is left behind
        for key in (
            "result.coverage_title",
            "score.not_probability",
            "answer.footnote",
            "card.show_full",
            "result.identified",
        ):
            assert _text(catalogs["en"], key) not in shown, (code, key)
        assert [card["id"] for card in state["evidence"]["text"]] == [
            card["id"] for card in english["evidence"]["text"]
        ]
        assert [claim["text"] for claim in state["answer"]["claims"]] == [
            claim["text"] for claim in english["answer"]["claims"]
        ]


def test_switching_language_keeps_an_unknown_photograph_unnamed_and_the_focus_in_place(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    english, arabic, back = (_at(reports, "switch-unknown", at) for at in ("en", "ar", "end"))
    assert arabic["result"]["heading"] == catalogs["ar"].messages["result.unknown"]
    for name in _every_name(reports):
        assert name not in arabic["result"]["body"]
    assert back["result"] == english["result"] and back["evidence"] == english["evidence"]
    # Tourism product T3: the Identify button is disabled while the photograph is looked at, so the focus goes
    # to Cancel and then to the result's heading, a static element that a change of language does not replace.
    assert english["focused"] == arabic["focused"] == back["focused"] == "result-title"


# ----- errors ---------------------------------------------------------------------------------------------


def test_errors_are_worded_by_their_code_and_english_keeps_the_service_sentence(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    codes = reports["_codes"]
    fr, en, ar = (_at(reports, "refused-image", at)["result"]["error"] for at in ("fr", "en", "end"))
    assert fr == catalogs["fr"].messages[f"error.{codes['image']}"]
    assert en == codes["image_detail"], "English shows the service's own sentence, as before T1"
    assert ar == catalogs["ar"].messages[f"error.{codes['image']}"]
    assert _at(reports, "overloaded-es")["result"]["error"] == catalogs["es"].messages["error.overloaded"]
    assert _at(reports, "network-ar")["result"]["error"] == catalogs["ar"].messages["error.network"]
    novel = _at(reports, "new-code", "ar")["result"]["error"]
    assert novel == _fill(_text(catalogs["ar"], "error.unknown"), "ar", code=NEW_CODE)
    assert _at(reports, "new-code")["result"]["error"] == "Something new."
    refused = _at(reports, "refused-question-ar")
    assert refused["answer"]["error"] == catalogs["ar"].messages[f"error.{codes['question']}"]
    assert refused["result"]["heading"] == _shown_name(reports, "ar", SPHINX), "the result stays"
    down = _at(reports, "unavailable-fr")
    assert down["service"] == {"state": "unavailable", "text": catalogs["fr"].messages["service.not_set_up"]}
    assert down["result"]["placeholder"] == " ".join(
        [
            _text(catalogs["fr"], f"error.{codes['unavailable']}"),
            _text(catalogs["fr"], "result.setup_steps"),
        ]
    )
    assert not [request for request in down["requests"] if request["method"] == "POST"]


def test_a_refused_file_is_explained_again_in_the_new_language(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    arabic = _at(reports, "file-refused", "ar")["upload"]["error"]
    unit = _text(catalogs["ar"], "format.kilobytes").replace("{value}", "").strip()
    assert "٣٩١" in arabic and unit in arabic  # 391 KB, in Arabic-Indic digits
    assert "The limit is 391 KB." in _at(reports, "file-refused")["upload"]["error"]


# ----- choosing the language ------------------------------------------------------------------------------


def test_the_language_comes_from_the_address_then_the_browser_then_english(reports: dict[str, Any]) -> None:
    for name, (_search, _languages, expected) in RESOLUTION.items():
        state = _at(reports, name)
        language = state["language"]
        assert (language["lang"], language["selected"]) == (expected, expected), name
        assert language["dir"] == ("rtl" if expected == "ar" else "ltr"), name
        assert language["history"] == [], "opening the page does not rewrite its address"
        assert state["forbidden"] == [], name


def test_a_catalog_that_cannot_be_loaded_falls_back_to_english_and_says_so(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    english = catalogs["en"].messages
    for name in ("catalog-missing", "catalog-of-another-language"):
        opened = _at(reports, name, "opened" if name == "catalog-missing" else "end")
        language = opened["language"]
        assert (language["lang"], language["dir"], language["selected"]) == ("en", "ltr", "en"), name
        assert language["draft"] == english["page.text_unavailable"], name
        assert opened["service"]["state"] == "ready"
        for key, text in language["translated"].items():
            if key != "language.draft":
                assert text == english[key.split(":", 1)[1] if key.startswith("@") else key], (name, key)
    recovered = _at(reports, "catalog-missing")["language"]
    assert (recovered["lang"], recovered["draft"]) == ("es", catalogs["es"].messages["language.draft"])


def test_without_any_catalog_the_page_shows_its_english_notice_and_sends_nothing(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "no-catalogs")
    language = state["language"]
    assert language["texts_missing"] and language["file_disabled"] and language["select_disabled"]
    assert state["service"] == {"state": "unavailable", "text": catalogs["en"].messages["page.texts_missing"]}
    assert language["lang"] == "en"
    # the page's own English text stays: no key is ever shown in place of a sentence
    for key, text in language["translated"].items():
        assert text == catalogs["en"].messages[key.split(":", 1)[1] if key.startswith("@") else key], key
    assert [request["address"] for request in state["requests"]] == [
        "/static/locales/en.json",
        "/static/locales/ar.json",
    ]
    assert not state["upload"]["preview"] and state["result"]["body"] is None


# ----- mixed direction and hostile text -------------------------------------------------------------------


def test_text_in_another_direction_is_marked_or_isolated(reports: dict[str, Any]) -> None:
    state = _at(reports, "known-ar", "answered")
    language = state["language"]
    for lang, direction in language["directions"]:
        assert direction == {"en": "ltr", "ar": "rtl"}.get(lang, direction), (lang, direction)
    # the answer's sentences and the passages are English text inside an Arabic page
    for claim in state["answer"]["claims"]:
        assert claim["text"] in language["english"]
    sphinx = reports["_landmarks"][SPHINX]
    assert sphinx["name_ar"] in language["arabic"] and sphinx["name_en"] in language["english"]
    # the visitor's question keeps the direction of what was typed and is not declared English
    assert QUESTION in language["isolated"] and QUESTION not in language["english"]
    assert PHOTO["name"] in language["isolated"], "the visitor's file name keeps its own direction"
    assert any(value.startswith("fake:") for value in language["english"]), (
        "the model id is English, isolated"
    )
    typed = _at(reports, "arabic-question")
    assert typed["requests"][-1]["question"] == ARABIC_QUESTION
    assert ARABIC_QUESTION in typed["language"]["isolated"]
    assert ARABIC_QUESTION not in typed["language"]["english"]
    french = _at(reports, "known-fr", "answered")["language"]
    assert QUESTION in french["isolated"] and sphinx["name_ar"] in french["arabic"]


def test_hostile_text_stays_text_in_arabic(reports: dict[str, Any]) -> None:
    report = reports["hostile-ar"]
    for at, state in report["snapshots"].items():
        assert state["forbidden"] == [], (at, state["forbidden"])
        assert all(link["href"].startswith(("https://", "http://")) for link in state["links"])
        assert all(image.startswith("/v1/evidence/images/") for image in state["images"])
    state = _at(reports, "hostile-ar")
    assert MARKUP in state["result"]["everything"] and MARKUP in state["answer"]["everything"]
    assert all(MARKUP in card["text"] for card in state["evidence"]["visual"] + state["evidence"]["text"])
    assert MARKUP in state["language"]["arabic"]
    assert any(MARKUP in value for value in state["language"]["isolated"])


def test_the_example_questions_are_sent_in_the_language_of_the_page(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    # tourism product T2: the chip sends the question it shows, with its language, which the service reads
    state = _at(reports, "chips-ar")
    chip = catalogs["ar"].messages["ask.chip_built"]
    sent = state["requests"][-1]
    assert (sent["question"], sent["fields"]) == (chip, ["image", "question", "locale"])
    assert state["language"]["translated"]["ask.chip_built"] == chip
    assert chip in state["language"]["isolated"]


def test_every_catalog_is_one_of_the_four_locales() -> None:
    assert sorted(locale.value for locale in Locale) == sorted(LOCALES)


# ----- review of T1 -------------------------------------------------------------------------------------


def test_texts_shown_before_the_service_answers_are_in_the_chosen_language(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    spanish = _at(reports, "limits-unavailable-es")
    messages = catalogs["es"].messages
    assert spanish["upload"]["hint"] == messages["upload.hint_default"]
    assert spanish["upload"]["privacy"] == messages["upload.privacy"]
    assert spanish["language"]["question_hint"] == messages["ask.hint"]
    waiting = _at(reports, "service-in-flight-ar")
    arabic = catalogs["ar"].messages
    assert waiting["service"] == {"state": "checking", "text": arabic["service.checking"]}
    assert waiting["language"]["placeholders"] == [
        arabic["result.placeholder"],
        arabic["answer.placeholder"],
        arabic["evidence.placeholder"],
        arabic["about.coverage_loading"],
    ]
    assert (
        "\u0663\u0669\u0661" in waiting["upload"]["hint"]
    )  # 391 KB, from /v1/limits, in Arabic-Indic digits


def test_every_rule_check_result_is_worded_in_the_language(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    from eye_of_ra.domain.corroboration import FactualSupport  # noqa: PLC0415 - only this test needs it

    for code in ("fr", "es", "ar"):
        checks = [
            check
            for claim in _at(reports, f"known-{code}", "answered")["answer"]["claims"]
            for check in claim["checks"]
        ]
        assert checks
        for check in checks:
            assert not any(word in check for word in ENGLISH_RESULTS), (code, check)
        support = {_text(catalogs[code], f"check.result_{value.value}") for value in FactualSupport}
        assert any(text in check for check in checks for text in support), code


def test_a_language_change_during_a_question_does_not_bring_back_the_previous_answer(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    switched = _at(reports, "language-during-a-question", "switched")
    assert switched["language"]["lang"] == "ar"
    assert switched["answer"]["loading"] and switched["answer"]["body"] is None
    assert switched["result"]["heading"] == _shown_name(reports, "ar", SPHINX), "the identification stays"
    done = _at(reports, "language-during-a-question")
    assert done["answer"]["body"] is not None and not done["answer"]["loading"]
    assert _sent(done)[-1][3] == "Who built it?"


def test_only_the_latest_choice_of_language_is_applied(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    for name in ("out-of-order-catalogs", "language-during-start"):
        before, end = _at(reports, name, "ar"), _at(reports, name)
        for state in (before, end):
            assert (state["language"]["lang"], state["language"]["dir"]) == ("ar", "rtl"), name
            assert state["language"]["selected"] == "ar"
            assert state["language"]["history"] == ["/?lang=ar"], name
        for key, text in end["language"]["translated"].items():
            assert text == catalogs["ar"].messages[key.split(":", 1)[1] if key.startswith("@") else key], (
                name,
                key,
            )
    started = _at(reports, "language-during-start")
    assert started["service"]["state"] == "ready", "the page still starts once its first catalog arrives"


def test_a_score_just_below_the_threshold_is_printed_below_it_in_every_language(
    reports: dict[str, Any],
) -> None:
    english, arabic = _at(reports, "near-threshold-en"), _at(reports, "near-threshold-ar")
    assert english["scores"] == ["0.5999"] and "0.6000" in english["result"]["details"][0]
    assert arabic["scores"] == ["\u0660\u066b\u0665\u0669\u0669\u0669"]
    assert "\u0660\u066b\u0666\u0660\u0660\u0660" in arabic["result"]["details"][0]


def test_without_the_names_file_the_page_does_not_claim_draft_names(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "names-unavailable-fr")
    assert catalogs["fr"].messages["about.names_draft"] not in state["coverage"]["summary"]
    assert state["result"]["heading"] == reports["_landmarks"][SPHINX]["name_en"]
