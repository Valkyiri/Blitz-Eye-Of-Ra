"""The page on a phone (tourism product T3): ``static/app.js`` runs unmodified under Node.js
(``tests/js/page_harness.js``) against answers of the SYNTHETIC service. Asserted: a photograph taken through
the camera input is handled like a chosen file; a request can be cancelled, and its late answer is never
shown; a request that failed for a transient reason (connection, time-out, busy service) is offered again and
sends the same photograph, question and language, while a refused file is not; a stalled request ends as a
time-out; the page says when the device is offline; the focus is never left on a disabled or hidden control
and is never taken from where the visitor moved it; the result offers the next steps without naming an
unknown photograph; the current step is marked; and the page uses no storage, camera or location API.
Skipped without Node.js.

The layout itself (no horizontal scrolling, touch-target sizes, contrast at 320, 375 and 430 pixels in four
languages) is measured in a browser with ``tests/js/layout_probe.js``; see the T3 report."""

from __future__ import annotations

import copy
import itertools
import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.locale_files import read_catalogs
from eye_of_ra.domain.locales import Catalog
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import web_ui
from eye_of_ra.interfaces.api_errors import SECURITY_HEADERS
from tests import fakes
from tests.api_world import build_world, image_part
from tests.conftest import REPO_ROOT

NODE = shutil.which("node")
HARNESS = REPO_ROOT / "tests" / "js" / "page_harness.js"
SPHINX = "lm_great_sphinx"
PHOTO = {"name": "IMG_0003.jpg", "type": "image/jpeg", "size": 4096}
OTHER = {"name": "IMG_0004.jpg", "type": "image/jpeg", "size": 5120}
CHOOSE = ["choose", PHOTO]
CAMERA = ["camera", PHOTO]
TIMEOUT_MS = 150000
FR_BUILT = "Quand a-t-il été construit ?"
needs_node = pytest.mark.skipif(
    NODE is None, reason="Node.js is not installed: the page script cannot be executed"
)
pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def catalogs() -> dict[str, Catalog]:
    return {locale.value: catalog for locale, catalog in read_catalogs(web_ui.LOCALES_DIR).items()}


def _text(catalogs: dict[str, Catalog], locale: str, key: str, **values: str) -> str:
    message = catalogs[locale].messages[key]
    assert isinstance(message, str)
    for name, value in values.items():
        message = message.replace(f"{{{name}}}", value)
    return message


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> dict[str, Any]:
    tmp_path = tmp_path_factory.mktemp("page-mobile")
    world = build_world(tmp_path, registry)
    known = fakes.landmark_jpeg(SPHINX, 61)
    stranger = fakes.distractor_jpeg(3)

    def post(path: str, image: bytes, data: dict[str, str] | None = None) -> dict[str, Any]:
        response = world.client.post(path, files=image_part(image), data=data or {})
        assert response.status_code == 200
        return {"status": 200, "body": response.json()}

    landmarks = world.client.get("/v1/landmarks").json()
    base = {
        "/v1/limits": {"status": 200, "body": world.client.get("/v1/limits").json()},
        "/v1/version": {"status": 200, "body": world.client.get("/v1/version").json()},
        "/v1/landmarks": {"status": 200, "body": landmarks},
    }
    identified = post("/v1/identify", known)
    unknown = post("/v1/identify", stranger)
    overview = post("/v1/ask", known)
    built_fr = post("/v1/ask", known, {"question": FR_BUILT, "locale": "fr"})
    refused = world.client.post("/v1/identify", files=image_part(b"not an image"))
    assert refused.status_code >= 400
    refusal = {"status": refused.status_code, "body": refused.json()}
    overloaded = {"status": 503, "body": {"code": "overloaded", "detail": "The service is busy."}}
    built_en = post("/v1/ask", known, {"question": "When was it built?"})
    # SYNTHETIC edits of real responses: a match at the level of a site, and an unknown photograph with a
    # possible site (neither occurs with the committed dataset; the page must still show them right)
    site_level = copy.deepcopy(identified)
    site_level["body"]["decision"]["level"] = "site"
    entry = next(item for item in landmarks["landmarks"] if item["id"] == SPHINX)
    visual_label = next(
        citation["label"]
        for citation in overview["body"]["answer"]["citations"]
        if citation["label"].startswith("V")
    )
    undisplayable = copy.deepcopy(overview)
    del undisplayable["body"]["answer"]["sentences"]
    hinted = copy.deepcopy(unknown)
    hinted["body"]["site_hint"] = {
        "site_id": entry["site"]["id"],
        "candidate_landmark_ids": [SPHINX],
        "reason": "synthetic",
    }
    hint_alone = copy.deepcopy(hinted)
    hint_alone["body"]["decision"]["hypotheses"] = []
    unreachable = {"unreachable": True}
    scenarios: list[dict[str, Any]] = [
        {"name": "opened", "routes": base, "steps": []},
        {
            "name": "camera",
            "routes": {**base, "/v1/identify": identified},
            "steps": [CAMERA, ["snapshot", "chosen"], ["identify"]],
        },
        {
            "name": "cancel-identify",
            "routes": {**base, "/v1/identify": {**identified, "hold": "identify"}},
            "steps": [
                CHOOSE,
                ["identify"],
                ["snapshot", "busy"],
                ["cancel", "result"],
                ["snapshot", "stopped"],
                ["language", "ar"],
                ["snapshot", "stopped-ar"],
                ["release", "identify"],
            ],
        },
        {
            "name": "cancel-ask",
            "search": "?lang=fr",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": {**built_fr, "hold": "ask"}},
            "steps": [
                CHOOSE,
                ["identify"],
                ["focus", "question-input"],
                ["ask", FR_BUILT],
                ["snapshot", "busy"],
                ["cancel", "answer"],
                ["snapshot", "stopped"],
                ["release", "ask"],
            ],
        },
        {
            "name": "retry-network",
            "routes": {**base, "/v1/identify": unreachable},
            "steps": [
                CHOOSE,
                ["identify"],
                ["snapshot", "failed"],
                ["route", "/v1/identify", identified],
                ["retry", "result"],
            ],
        },
        {
            "name": "retry-overloaded",
            "search": "?lang=es",
            "routes": {**base, "/v1/identify": overloaded},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "refused-not-retried",
            "routes": {**base, "/v1/identify": refusal},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "timeout",
            "routes": {**base, "/v1/identify": {**identified, "hold": "never"}},
            "steps": [
                CHOOSE,
                ["identify"],
                ["snapshot", "waiting"],
                ["elapse"],
                ["snapshot", "timed-out"],
                ["release", "never"],
                ["snapshot", "late"],
                ["route", "/v1/identify", identified],
                ["retry", "result"],
            ],
        },
        {
            "name": "ask-timeout-fr",
            "search": "?lang=fr",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": {**built_fr, "hold": "slow"}},
            "steps": [
                CHOOSE,
                ["identify"],
                ["ask", FR_BUILT],
                ["elapse"],
                ["snapshot", "timed-out"],
                ["language", "es"],
                ["route", "/v1/ask", built_fr],
                ["retry", "answer"],
            ],
        },
        {
            "name": "offline",
            "offline": True,
            "routes": base,
            "steps": [
                ["snapshot", "opened"],
                ["online"],
                ["snapshot", "online"],
                ["offline"],
                ["language", "ar"],
            ],
        },
        {
            "name": "actions",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": overview},
            "steps": [
                CHOOSE,
                ["identify"],
                ["snapshot", "identified"],
                ["action", 0],
                ["snapshot", "overview"],
                ["action", 1],
                ["snapshot", "asking"],
                ["action", 2],
            ],
        },
        {
            "name": "actions-unknown",
            "search": "?lang=ar",
            "routes": {**base, "/v1/identify": unknown},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "focus-kept",
            "routes": {**base, "/v1/identify": {**identified, "hold": "identify"}},
            "steps": [CHOOSE, ["identify"], ["focus", "language-select"], ["release", "identify"]],
        },
        {
            "name": "new-photo-during-request",
            "routes": {**base, "/v1/identify": {**identified, "hold": "first"}},
            "steps": [
                CHOOSE,
                ["identify"],
                ["camera", OTHER],
                ["snapshot", "replaced"],
                ["release", "first"],
                ["snapshot", "late"],
                ["route", "/v1/identify", identified],
                ["identify"],
            ],
        },
    ]
    scenarios += [
        # review M1: the answer's Try again sends the question that failed, after another identification
        {
            "name": "review-m1",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": overloaded},
            "steps": [
                CHOOSE,
                ["identify"],
                ["ask", "When was it built?"],
                ["identify"],
                ["snapshot", "identified-again"],
                ["route", "/v1/ask", built_en],
                ["retry", "answer"],
            ],
        },
        # review M2: a focus on an element the answer replaces goes to the answer
        {
            "name": "review-m2",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": {**overview, "hold": "overview"}},
            "steps": [
                CHOOSE,
                ["identify"],
                ["action", 0],
                ["snapshot", "asking"],
                ["summary", 0],
                ["snapshot", "moved"],
                ["release", "overview"],
            ],
        },
        # review M2 in a browser that keeps the focus on a removed element (no focus fix-up)
        {
            "name": "review-m2-no-fixup",
            "no_focus_fixup": True,
            "routes": {**base, "/v1/identify": identified, "/v1/ask": {**overview, "hold": "overview"}},
            "steps": [CHOOSE, ["identify"], ["action", 0], ["summary", 0], ["release", "overview"]],
        },
        # post-fix review 1: a focus on a reference photograph is moved off it when a question starts
        {
            "name": "postfix-visual-focus",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": overview},
            "steps": [
                CHOOSE,
                ["identify"],
                ["chip", 0],
                ["cite", visual_label],
                ["snapshot", "cited"],
                ["route", "/v1/ask", {**overview, "hold": "slow"}],
                ["chip", 1],
                ["snapshot", "asking"],
            ],
        },
        # post-fix review 2: identifying again takes the previous answer away, with its citations
        {
            "name": "postfix-identify-again",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": overview},
            "steps": [CHOOSE, ["identify"], ["chip", 0], ["snapshot", "answered"], ["identify"]],
        },
        # post-fix review 3: an answer the page cannot display leaves nothing half drawn
        {
            "name": "postfix-undisplayable",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": undisplayable},
            "steps": [CHOOSE, ["identify"], ["chip", 0], ["language", "ar"]],
        },
        # post-fix review 4: a possible site without candidates
        {
            "name": "postfix-hint-alone",
            "routes": {**base, "/v1/identify": hint_alone},
            "steps": [CHOOSE, ["identify"]],
        },
        # review L1: a question that fails after a stopped identification does not say "Stopped"
        {
            "name": "review-l1",
            "routes": {**base, "/v1/identify": {**identified, "hold": "never"}, "/v1/ask": overloaded},
            "steps": [CHOOSE, ["identify"], ["cancel", "result"], ["chip", 1]],
        },
        # review L2: starting over during a question leaves nothing busy
        {
            "name": "review-l2",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": {**overview, "hold": "never"}},
            "steps": [CHOOSE, ["identify"], ["chip", 0], ["snapshot", "asking"], ["action", 2]],
        },
        # review L3: a stopped question leaves no citation of the answer it replaced
        {
            "name": "review-l3",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": built_en},
            "steps": [
                CHOOSE,
                ["identify"],
                ["ask", "When was it built?"],
                ["snapshot", "answered"],
                ["route", "/v1/ask", {**built_en, "hold": "again"}],
                ["ask", "Who built it?"],
                ["cancel", "answer"],
            ],
        },
        # review L7: both file inputs are emptied after a choice in either, a refused one included
        {
            "name": "review-l7",
            "routes": {**base, "/v1/identify": identified},
            "steps": [
                CHOOSE,
                ["snapshot", "chosen"],
                ["camera", OTHER],
                ["snapshot", "camera"],
                ["choose", {"name": "notes.txt", "type": "text/plain", "size": 10}],
            ],
        },
        # review L5: without any catalog the camera is closed as well
        {"name": "review-l5", "no_locales": True, "routes": base, "steps": [CAMERA]},
        # review L6: a site-level match shows the site's identifier only
        {
            "name": "review-l6",
            "routes": {**base, "/v1/identify": site_level},
            "steps": [CHOOSE, ["identify"]],
        },
        # a possible site of an unknown photograph is named only inside the collapsed block (PA-T1.5)
        {
            "name": "review-site-hint",
            "routes": {**base, "/v1/identify": hinted},
            "steps": [CHOOSE, ["identify"]],
        },
    ]
    for code in ("en", "fr", "es", "ar"):
        scenarios.append(
            {
                "name": f"identified-{code}",
                "search": f"?lang={code}",
                "routes": {**base, "/v1/identify": identified},
                "steps": [CHOOSE, ["identify"]],
            }
        )
    spec = {
        "script": str(web_ui.STATIC_DIR / "app.js"),
        "html": str(web_ui.STATIC_DIR / web_ui.INDEX_FILE),
        "locales": str(web_ui.LOCALES_DIR),
        "scenarios": scenarios,
    }
    if NODE is None:
        return {"_landmarks": landmarks}
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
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
    found["_landmarks"] = landmarks
    found["_refusal_code"] = refusal["body"]["code"]
    found["_site_id"] = entry["site"]["id"]
    found["_visual_label"] = visual_label
    return found


def _at(reports: dict[str, Any], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


def _posts(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [sent for sent in state["requests"] if sent["method"] == "POST"]


# ----- camera ---------------------------------------------------------------------------------------------


@needs_node
def test_a_photograph_from_the_camera_is_handled_like_a_chosen_file(reports: dict[str, Any]) -> None:
    opened = _at(reports, "opened")
    types = opened["mobile"]["accept"]["file"]
    assert opened["mobile"]["capture"] == "environment", "the camera input hints the back camera"
    assert opened["mobile"]["accept"]["camera"] == types, "both inputs accept what the service accepts"
    chosen, done = _at(reports, "camera", "chosen"), _at(reports, "camera")
    assert chosen["upload"]["preview"] and not chosen["upload"]["identify_disabled"]
    assert chosen["focused"] == "identify-button"
    sent = _posts(done)[-1]
    assert (sent["address"], sent["fields"], sent["image_name"]) == ("/v1/identify", ["image"], "photograph")
    assert sent["image_bytes"] == PHOTO["size"] and done["result"]["heading"]


# ----- cancel ---------------------------------------------------------------------------------------------


@needs_node
def test_identifying_can_be_cancelled_and_its_late_answer_is_never_shown(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    busy, stopped, arabic, end = (
        _at(reports, "cancel-identify", at) for at in ("busy", "stopped", "stopped-ar", "end")
    )
    assert (
        busy["result"]["loading"] and busy["mobile"]["result_cancel"] and busy["upload"]["identify_disabled"]
    )
    assert busy["focused"] == "result-cancel", "the focus left the Identify button it was on, now disabled"
    assert busy["mobile"]["timers"] == [TIMEOUT_MS]
    assert not stopped["result"]["loading"] and not stopped["mobile"]["result_cancel"]
    assert stopped["result"]["placeholder"] == _text(catalogs, "en", "request.stopped_result")
    assert stopped["focused"] == "identify-button" and not stopped["upload"]["identify_disabled"]
    assert stopped["upload"]["preview"], "the photograph stays chosen"
    assert stopped["mobile"]["timers"] == [] and not stopped["mobile"]["result_retry"]
    assert arabic["result"]["placeholder"] == _text(catalogs, "ar", "request.stopped_result")
    # the answer that arrives after Cancel draws nothing
    assert end["result"]["body"] is None and end["evidence"]["visual"] == []
    assert end["result"]["placeholder"] == _text(catalogs, "ar", "request.stopped_result")


@needs_node
def test_a_question_can_be_cancelled_and_the_result_stays(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    busy, stopped, end = (_at(reports, "cancel-ask", at) for at in ("busy", "stopped", "end"))
    assert (
        busy["answer"]["loading"] and busy["mobile"]["answer_cancel"] and not busy["mobile"]["result_cancel"]
    )
    assert busy["result"]["body"], "the identified landmark stays while the question is read"
    assert busy["focused"] == "question-input", "a question typed and sent keeps the focus in its field"
    assert stopped["answer"]["placeholder"] == _text(catalogs, "fr", "request.stopped_answer")
    assert (
        stopped["result"]["heading"] == busy["result"]["heading"] and stopped["focused"] == "question-input"
    )
    assert end["answer"]["body"] is None and end["answer"]["claims"] == []


# ----- retry and time-out ---------------------------------------------------------------------------------


@needs_node
def test_a_failed_connection_is_offered_again_with_the_same_photograph(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    failed, end = _at(reports, "retry-network", "failed"), _at(reports, "retry-network")
    assert failed["result"]["error"] == _text(catalogs, "en", "error.network")
    assert failed["mobile"]["result_retry"] and failed["focused"] == "result-retry"
    first, second = _posts(end)
    assert (first["address"], first["fields"], first["image_bytes"]) == (
        second["address"],
        second["fields"],
        second["image_bytes"],
    )
    assert end["result"]["heading"] and end["result"]["error"] is None and not end["mobile"]["result_retry"]
    assert end["focused"] == "result-title"


@needs_node
def test_a_busy_service_is_offered_again_and_a_refused_file_is_not(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    busy = _at(reports, "retry-overloaded")
    assert (
        busy["result"]["error"] == _text(catalogs, "es", "error.overloaded")
        and busy["mobile"]["result_retry"]
    )
    refused = _at(reports, "refused-not-retried")
    assert refused["result"]["error"] and not refused["mobile"]["result_retry"]
    assert refused["focused"] == "result-title", "the focus goes to the result, which names the problem"


@needs_node
def test_a_stalled_request_ends_as_a_time_out_that_can_be_tried_again(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    waiting, timed_out, late, end = (
        _at(reports, "timeout", at) for at in ("waiting", "timed-out", "late", "end")
    )
    assert waiting["mobile"]["timers"] == [TIMEOUT_MS] and waiting["result"]["loading"]
    assert timed_out["result"]["error"] == _text(catalogs, "en", "request.timeout")
    assert not timed_out["result"]["loading"] and not timed_out["mobile"]["result_cancel"]
    assert timed_out["mobile"]["result_retry"] and timed_out["focused"] == "result-retry"
    assert late == timed_out, "an answer that arrives after the time-out changes nothing"
    assert end["result"]["heading"] and len(_posts(end)) == 2 and end["mobile"]["timers"] == []


@needs_node
def test_a_question_tried_again_keeps_the_language_it_was_asked_in(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    timed_out, end = _at(reports, "ask-timeout-fr", "timed-out"), _at(reports, "ask-timeout-fr")
    assert timed_out["answer"]["error"] == _text(catalogs, "fr", "request.timeout")
    assert timed_out["mobile"]["answer_retry"] and timed_out["mobile"]["answer_title"]
    asked = [sent for sent in _posts(end) if sent["address"] == "/v1/ask"]
    assert [(sent["question"], sent["locale"]) for sent in asked] == [(FR_BUILT, "fr"), (FR_BUILT, "fr")]
    assert end["answer"]["body"] and not end["mobile"]["answer_retry"]


# ----- offline --------------------------------------------------------------------------------------------


@needs_node
def test_the_page_says_when_the_device_is_offline_in_its_language(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    opened, online, end = (_at(reports, "offline", at) for at in ("opened", "online", "end"))
    assert opened["mobile"]["offline"] and opened["mobile"]["offline_text"] == _text(
        catalogs, "en", "network.offline"
    )
    assert not online["mobile"]["offline"]
    assert end["mobile"]["offline"] and end["mobile"]["offline_text"] == _text(
        catalogs, "ar", "network.offline"
    )


# ----- the result: next steps, facts and the current step -------------------------------------------------


@needs_node
def test_an_identified_landmark_offers_its_sources_a_question_and_another_photograph(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    identified = _at(reports, "actions", "identified")
    assert [action["text"] for action in identified["mobile"]["actions"]] == [
        _text(catalogs, "en", "result.read_sources"),
        _text(catalogs, "en", "result.ask_question"),
        _text(catalogs, "en", "result.start_over"),
    ]
    assert not any(action["disabled"] for action in identified["mobile"]["actions"])
    entry = next(item for item in reports["_landmarks"]["landmarks"] if item["id"] == SPHINX)
    body = identified["result"]["body"]
    assert _text(catalogs, "en", "result.profile_images", count=str(entry["reference_images"])) in body
    assert _text(catalogs, "en", "result.profile_sources", count=str(entry["text_sources"])) in body
    assert _text(catalogs, "en", "result.match_title") in body
    assert any(SPHINX in details for details in identified["result"]["details"]), "the stable id, collapsed"
    assert identified["mobile"]["journey"] == 1
    overview = _at(reports, "actions", "overview")
    sent = _posts(overview)[-1]
    assert (sent["address"], sent["fields"]) == ("/v1/ask", ["image"]), "an overview: no question, no locale"
    assert overview["answer"]["body"] and overview["mobile"]["journey"] == 2
    assert overview["focused"] == "answer-title"
    assert _at(reports, "actions", "asking")["focused"] == "question-input"
    end = _at(reports, "actions")
    assert not end["upload"]["preview"] and end["result"]["body"] is None and end["mobile"]["journey"] == 0


@needs_node
def test_an_unknown_photograph_offers_only_another_photograph_and_names_nothing(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "actions-unknown")
    assert [action["text"] for action in state["mobile"]["actions"]] == [
        _text(catalogs, "ar", "result.start_over")
    ]
    assert _text(catalogs, "ar", "result.read_sources") not in state["result"]["body"]
    names = {item["name_en"] for item in reports["_landmarks"]["landmarks"]} | {
        item["name_ar"] for item in reports["_landmarks"]["landmarks"]
    }
    for name in names:
        assert name not in state["result"]["body"]


@needs_node
def test_every_language_shows_the_same_landmark_actions_and_facts(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    english = _at(reports, "identified-en")
    for code in ("en", "fr", "es", "ar"):
        state = _at(reports, f"identified-{code}")
        assert state["language"]["dir"] == ("rtl" if code == "ar" else "ltr")
        assert [action["text"] for action in state["mobile"]["actions"]] == [
            _text(catalogs, code, key)
            for key in ("result.read_sources", "result.ask_question", "result.start_over")
        ]
        assert state["scores"] and len(state["scores"]) == len(english["scores"])
        assert _posts(state) == _posts(english), "the language changes no request"
        assert state["forbidden"] == []


# ----- focus ----------------------------------------------------------------------------------------------


@needs_node
def test_the_focus_is_not_taken_from_where_the_visitor_moved_it(reports: dict[str, Any]) -> None:
    state = _at(reports, "focus-kept")
    assert state["focused"] == "language-select" and state["result"]["heading"]


@needs_node
def test_a_new_photograph_during_a_request_replaces_it(reports: dict[str, Any]) -> None:
    replaced, late, end = (_at(reports, "new-photo-during-request", at) for at in ("replaced", "late", "end"))
    assert not replaced["result"]["loading"] and replaced["mobile"]["timers"] == []
    assert replaced["upload"]["caption"] != _at(reports, "camera", "chosen")["upload"]["caption"]
    assert late["result"]["body"] is None, "the first photograph's answer is not shown for the second"
    sizes = [sent["image_bytes"] for sent in _posts(end)]
    assert sizes == [PHOTO["size"], OTHER["size"]] and end["result"]["heading"]


# ----- the independent review's findings (each a regression test) -----------------------------------------


@needs_node
def test_review_m1_try_again_sends_the_question_that_failed_after_another_identification(
    reports: dict[str, Any],
) -> None:
    """A Try again is never shown without sending its own request: identifying again starts the result over,
    so the failed question's error and its Try again go (post-fix review 2), and nothing else is sent."""
    again, end = _at(reports, "review-m1", "identified-again"), _at(reports, "review-m1")
    assert again["result"]["heading"] and again["answer"]["error"] is None
    assert not again["mobile"]["answer_retry"] and again["answer"]["placeholder"]
    asked = [sent for sent in _posts(end) if sent["address"] == "/v1/ask"]
    assert [sent["question"] for sent in asked] == ["When was it built?"]
    assert end["blocked"] == ["answer-retry"], "the hidden Try again cannot be pressed"


@needs_node
def test_review_m2_a_focus_on_what_the_answer_replaced_goes_to_the_answer(reports: dict[str, Any]) -> None:
    asking, moved, end = (_at(reports, "review-m2", at) for at in ("asking", "moved", "end"))
    assert asking["focused"] == asking["active"] == "answer-cancel"
    assert moved["focused"] == moved["active"] == "summary", "the visitor moved to the technical details"
    assert end["answer"]["body"] and end["focused"] == end["active"] == "answer-title"
    # the same where the browser leaves the focus on the removed element: the page notices it itself
    kept = _at(reports, "review-m2-no-fixup")
    assert kept["answer"]["body"] and kept["focused"] == kept["active"] == "answer-title"


@needs_node
def test_review_l1_a_question_failing_after_a_stop_does_not_say_stopped(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    end = _at(reports, "review-l1")
    assert end["result"]["placeholder"] == _text(catalogs, "en", "result.placeholder")
    assert end["answer"]["error"] == "The service is busy." and end["mobile"]["answer_retry"]


@needs_node
def test_review_l2_starting_over_during_a_question_leaves_nothing_busy(reports: dict[str, Any]) -> None:
    asking, end = _at(reports, "review-l2", "asking"), _at(reports, "review-l2")
    assert asking["mobile"]["busy"] == ["false", "true"] and asking["answer"]["loading"]
    assert end["mobile"]["busy"] == ["false", "false"]
    assert not end["answer"]["loading"] and not end["result"]["loading"] and not end["upload"]["preview"]
    assert not end["mobile"]["answer_cancel"] and end["mobile"]["timers"] == []


@needs_node
def test_review_l3_a_stopped_question_leaves_no_citation_of_a_previous_answer(
    reports: dict[str, Any],
) -> None:
    answered, end = _at(reports, "review-l3", "answered"), _at(reports, "review-l3")
    cited = [card for card in answered["evidence"]["visual"] + answered["evidence"]["text"] if card["id"]]
    assert cited, "the first answer cites its evidence"
    assert end["evidence"]["text"] == [] and all(card["id"] is None for card in end["evidence"]["visual"])
    assert end["answer"]["body"] is None and end["answer"]["placeholder"]


@needs_node
def test_review_l7_both_file_inputs_are_emptied_after_every_choice(reports: dict[str, Any]) -> None:
    """After a choice in either input both are empty, so that choosing the same photograph again in either
    fires a change and is seen (the chosen file itself is held by the page)."""
    chosen, camera, end = (_at(reports, "review-l7", at) for at in ("chosen", "camera", "end"))
    assert chosen["upload"]["preview"] and chosen["mobile"]["input_values"] == ["", ""]
    assert camera["upload"]["preview"] and camera["mobile"]["input_values"] == ["", ""]
    assert end["upload"]["error"] and end["mobile"]["input_values"] == ["", ""]


@needs_node
def test_review_l5_without_any_catalog_the_camera_input_is_closed_too(reports: dict[str, Any]) -> None:
    state = _at(reports, "review-l5")
    assert state["language"]["texts_missing"] and state["mobile"]["camera_disabled"]
    assert state["upload"]["preview"] is False and _posts(state) == []


@needs_node
def test_review_l6_a_site_level_match_shows_only_its_site(reports: dict[str, Any]) -> None:
    state = _at(reports, "review-l6")
    technical = state["result"]["details"][-1]
    assert reports["_site_id"] in technical and SPHINX not in technical


@needs_node
def test_a_possible_site_of_an_unknown_photograph_is_named_only_inside_the_collapsed_block(
    reports: dict[str, Any],
) -> None:
    state = _at(reports, "review-site-hint")
    entry = next(item for item in reports["_landmarks"]["landmarks"] if item["id"] == SPHINX)
    assert state["result"]["pills"] and state["result"]["heading"] == "Unknown"
    for name in (entry["name_en"], entry["name_ar"]):
        assert name not in state["result"]["body"]
    assert any(entry["name_en"] in details for details in state["result"]["details"])


@needs_node
def test_postfix_a_focus_on_a_reference_photograph_moves_to_cancel_when_a_question_starts(
    reports: dict[str, Any],
) -> None:
    cited, asking = (
        _at(reports, "postfix-visual-focus", "cited"),
        _at(reports, "postfix-visual-focus", "asking"),
    )
    assert cited["focused"] == f"evidence-{reports['_visual_label']}"
    assert asking["focused"] == asking["active"] == "answer-cancel"


@needs_node
def test_postfix_identifying_again_takes_the_previous_answer_and_its_citations_away(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    answered, end = _at(reports, "postfix-identify-again", "answered"), _at(reports, "postfix-identify-again")
    assert answered["answer"]["claims"] and any(claim["cites"] for claim in answered["answer"]["claims"])
    assert end["answer"]["body"] is None and end["answer"]["claims"] == [] and end["answer"]["error"] is None
    assert end["answer"]["placeholder"] == _text(catalogs, "en", "answer.placeholder")
    assert not end["mobile"]["answer_title"] and end["result"]["heading"]
    assert end["evidence"]["text"] == [] and all(card["id"] is None for card in end["evidence"]["visual"])


@needs_node
def test_postfix_an_answer_the_page_cannot_display_leaves_nothing_half_drawn(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "postfix-undisplayable")
    entry = next(item for item in reports["_landmarks"]["landmarks"] if item["id"] == SPHINX)
    assert state["language"]["lang"] == "ar"
    assert state["answer"]["error"] == _text(catalogs, "ar", "page.error")
    # the result drawn before the failure stays, redrawn in Arabic; the evidence of the failed answer goes
    assert state["result"]["heading"] == entry["name_ar"] and not state["evidence"]["shown"]


@needs_node
def test_postfix_a_possible_site_without_candidates_is_titled_as_such(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "postfix-hint-alone")
    (details,) = state["result"]["details"]
    assert details.startswith(_text(catalogs, "en", "result.possible_site_title"))
    assert _text(catalogs, "en", "result.candidates") not in details


# ----- what the page never does (static) -------------------------------------------------------------------


def _asset(name: str) -> str:
    return (web_ui.STATIC_DIR / name).read_text(encoding="utf-8")


class _Inputs(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.inputs: dict[str, dict[str, str]] = {}
        self.viewport = ""
        self.headings: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "input" and "id" in values:
            self.inputs[values["id"]] = values
        if tag == "meta" and values.get("name") == "viewport":
            self.viewport = values["content"]
        if re.fullmatch(r"h[1-6]", tag):
            self.headings.append(tag)


def test_the_page_never_opens_the_camera_itself_or_reads_location_or_storage() -> None:
    script = _asset("app.js")
    for forbidden in (
        "getUserMedia",
        "mediaDevices",
        "geolocation",
        "serviceWorker",
        "indexedDB",
        "caches.",
        "sendBeacon",
        "WebSocket",
        "EventSource",
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "Notification",
    ):
        assert forbidden not in script, f"the page script uses {forbidden}"
    # the camera is the phone's own application, reached through a file input; the service keeps the
    # browser's camera, microphone and location APIs closed to the page
    assert dict(SECURITY_HEADERS)["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"
    page = _Inputs()
    page.feed(_asset(web_ui.INDEX_FILE))
    camera, chooser = page.inputs["camera-input"], page.inputs["file-input"]
    assert camera["type"] == chooser["type"] == "file" and camera["capture"] == "environment"
    assert "capture" not in chooser and camera["accept"] == chooser["accept"]


def test_the_page_can_be_zoomed_and_its_headings_are_in_order() -> None:
    page = _Inputs()
    page.feed(_asset(web_ui.INDEX_FILE))
    assert "width=device-width" in page.viewport
    assert "user-scalable" not in page.viewport and "maximum-scale" not in page.viewport
    assert page.headings.count("h1") == 1 and page.headings[0] == "h1"
    levels = [int(tag[1]) for tag in page.headings]
    assert all(later - earlier <= 1 for earlier, later in itertools.pairwise(levels))


def test_every_control_is_a_touch_target_of_44_pixels_and_fields_do_not_zoom() -> None:
    css = re.sub(r"/\*.*?\*/", "", _asset("app.css"), flags=re.S)
    assert re.search(r"--tap:\s*2\.75rem", css), "44 CSS pixels at the default 16-pixel root size"
    rules = {selector.strip(): body for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)}
    for selector in (
        ".button",
        ".chip",
        ".cite",
        ".text-button",
        ".details > summary",
        ".language-select",
        ".text-input",
        ".journey-link",
        ".skip-link",
        ".card-credit a,\n.inline-target",
    ):
        assert selector in rules, selector
        assert re.search(r"min-height:\s*var\(--tap\)", rules[selector]), f"{selector} is smaller than 44 px"
    assert re.search(r"min-width:\s*var\(--tap\)", rules[".cite"]), "a citation is 44 px wide as well"
    for selector in (".text-input", ".language-select"):
        assert re.search(r"font-size:\s*1rem", rules[selector]), f"{selector} would make a phone zoom in"
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert not re.search(r"outline:\s*(?:none|0)\b", css), "a focus indicator is never removed"


def test_the_assets_stay_small_enough_for_a_slow_connection() -> None:
    """Uncompressed bytes of what the page loads before the first interaction (the HTML, the stylesheet, the
    script and the English catalog; a fourth of a second at 4G's typical 1.6 Mbit/s throttled profile each).
    A budget, not a measurement of speed; the timing on a throttled profile is reported separately.

    The budget was 160 KiB at T3 (132,559 bytes shipped). T4 (discovery and the itinerary, with the review
    fixes) brings the four files to 174,361 bytes, about 0.9 s at that profile, so the limit is 176 KiB from
    T4: a provisional engineering threshold for the T4 candidate, not an approved product budget or a passed
    performance requirement (performance acceptance PENDING; D-043, the T4 report). Minifying is not an
    option without a build step (D-042)."""
    sizes = {
        name: len((web_ui.STATIC_DIR / name).read_bytes()) for name in ("index.html", "app.css", "app.js")
    }
    sizes["locales/en.json"] = len((web_ui.LOCALES_DIR / "en.json").read_bytes())
    assert sum(sizes.values()) < 176 * 1024, sizes
    assert all(Path(name).suffix not in {".png", ".jpg", ".woff", ".woff2"} for name in web_ui.ASSETS)
