"""The page script is executed (Milestone 10 review): ``static/app.js`` runs unmodified under Node.js in a
stand-in for the browser (``tests/js/page_harness.js``) against responses the SYNTHETIC service actually
produced, and what a visitor would see is asserted: an unknown photograph is never given a name, a refused
question does not wipe the recognition result, an answer the page cannot display is said to be that, text
from the service never becomes markup, and nothing is sent before a photograph is acceptable.

Skipped where Node.js is not installed (it is on the CI image). Rendering, layout and focus are not covered
here: they were looked at in real browsers (reports/milestone_10_api_demo.md).
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from typing import Any

import pytest

from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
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
SPHINX = "lm_great_sphinx"
MARKUP = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
PAGE_ERROR = "This page could not display the service's answer, so nothing is shown for it."
PHOTO = {"name": f"holiday {MARKUP}.jpg", "type": "image/jpeg", "size": 1234}
CHOOSE = ["choose", PHOTO]


def _ok(body: Any) -> dict[str, Any]:
    return {"status": 200, "body": body}


@pytest.fixture(scope="module")
def reports(
    tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry
) -> dict[str, dict[str, Any]]:
    """Every scenario in one Node.js process; each test reads the report of its scenario."""
    tmp_path = tmp_path_factory.mktemp("page")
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

    down = create_app(unavailable, Settings(_env_file=None))
    from fastapi.testclient import TestClient  # noqa: PLC0415 - only this fixture needs a second client

    refused_service = TestClient(down).get("/v1/version")
    base: dict[str, dict[str, Any]] = {
        "/v1/limits": _ok(client.get("/v1/limits").json()),
        "/v1/version": _ok(client.get("/v1/version").json()),
        "/v1/landmarks": _ok(client.get("/v1/landmarks").json()),
    }
    identified = post("/v1/identify", known)
    answered = post("/v1/ask", known, "When was it built?")
    overview = post("/v1/ask", known)
    unknown = post("/v1/identify", stranger)
    unknown_asked = post("/v1/ask", stranger, "What is this?")
    refused_question = post("/v1/ask", known, "x" * 900)
    refused_image = post("/v1/identify", b"not a photograph")
    assert (identified["status"], unknown["status"], refused_question["status"], refused_image["status"]) == (
        200,
        200,
        422,
        400,
    )
    names = {item["id"]: item for item in base["/v1/landmarks"]["body"]["landmarks"]}

    weak = copy.deepcopy(identified)
    weak["body"]["coverage_flags"] = [*weak["body"]["coverage_flags"], "low_confidence_identification"]
    site_level = copy.deepcopy(identified)
    site_level["body"]["decision"]["level"] = "site"
    tie = copy.deepcopy(unknown)
    threshold = base["/v1/version"]["body"]["threshold"]
    tie["body"]["versions"]["threshold"] = threshold
    tie["body"]["decision"]["hypotheses"][0]["score"] = threshold - 1.2e-7
    links_only = copy.deepcopy(identified)
    for item in links_only["body"]["visual_evidence"]:
        item["thumbnail_url"] = None
    persisted = copy.deepcopy(base)
    persisted["/v1/limits"]["body"]["images_persisted"] = True

    hostile_catalogue = copy.deepcopy(base["/v1/landmarks"])
    for item in hostile_catalogue["body"]["landmarks"]:
        item["name_en"] = f"{item['name_en']} {MARKUP}"
        item["name_ar"] = MARKUP
        item["site"]["name_en"] = MARKUP
    hostile = copy.deepcopy(answered)
    body = hostile["body"]
    for index, item in enumerate(body["visual_evidence"]):
        item["attribution_text"] = MARKUP
        item["license"] = MARKUP
        item["view_type"] = MARKUP
        item["source_url"] = ("javascript:alert(1)", "data:text/html,<script>x</script>", "//evil.example/x")[
            index % 3
        ]
        item["thumbnail_url"] = ("https://evil.example/x.jpg", "//evil.example/x.jpg", "javascript:alert(1)")[
            index % 3
        ]
    for item in body["text_evidence"]:
        item["text"] = f"{MARKUP} {item['text']}"
        item["attribution_text"] = MARKUP
        item["section"] = MARKUP
        item["source_url"] = "javascript:alert(document.domain)"
    body["answer"]["sentences"] = [
        f"{sentence} {MARKUP} [<b>] [V9] [T1" for sentence in body["answer"]["sentences"]
    ]
    body["answer"]["notices"] = [{"code": "x", "text": MARKUP}]
    for claim in body["answer"]["claims"]:
        claim["kind"] = MARKUP
        claim["as_of"] = MARKUP
        if claim["verification"]:
            claim["verification"]["reason"] = MARKUP
            claim["verification"]["citation_validity"] = MARKUP
    body["decision"]["reason"] = MARKUP

    half_identify = _ok({"decision": {"status": "identified"}})  # no hypotheses: the page cannot display it
    half_ask = copy.deepcopy(answered)
    del half_ask["body"]["answer"]

    scenarios: list[dict[str, Any]] = [
        {
            "name": "known",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": answered},
            "steps": [
                ["snapshot", "opened"],
                CHOOSE,
                ["snapshot", "chosen"],
                ["identify"],
                ["snapshot", "identified"],
                ["ask", "  When was it built?  "],
                ["snapshot", "answered"],
                ["cite", "T1"],
                ["toggle", 0],
            ],
        },
        {
            "name": "chips",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": overview},
            "steps": [CHOOSE, ["chip", 0], ["snapshot", "overview"], ["chip", 1]],
        },
        {
            "name": "unknown",
            "routes": {**base, "/v1/identify": unknown, "/v1/ask": unknown_asked},
            "steps": [CHOOSE, ["identify"], ["snapshot", "identified"], ["ask", "What is this?"]],
        },
        {
            "name": "refused-question",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": refused_question},
            "steps": [CHOOSE, ["identify"], ["ask", "a question the service refuses"]],
        },
        {
            "name": "refused-question-first",
            "routes": {**base, "/v1/ask": refused_question},
            "steps": [CHOOSE, ["ask", "a question the service refuses"]],
        },
        {
            "name": "unreadable-identify",
            "routes": {**base, "/v1/identify": half_identify},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "unreadable-answer",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": half_ask},
            "steps": [CHOOSE, ["identify"], ["ask", "When was it built?"]],
        },
        {
            "name": "not-json",
            "routes": {**base, "/v1/identify": {"status": 200, "not_json": True}},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "unreachable",
            "routes": {**base, "/v1/identify": {"unreachable": True}},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "refused-image",
            "routes": {**base, "/v1/identify": refused_image},
            "steps": [CHOOSE, ["identify"]],
        },
        {"name": "weak", "routes": {**base, "/v1/identify": weak}, "steps": [CHOOSE, ["identify"]]},
        {
            "name": "site-level",
            "routes": {**base, "/v1/identify": site_level},
            "steps": [CHOOSE, ["identify"]],
        },
        {"name": "tie", "routes": {**base, "/v1/identify": tie}, "steps": [CHOOSE, ["identify"]]},
        {
            "name": "links-only",
            "routes": {**base, "/v1/identify": links_only},
            "steps": [CHOOSE, ["identify"]],
        },
        {
            "name": "broken-thumbnails",
            "routes": {**base, "/v1/identify": identified},
            "steps": [CHOOSE, ["identify"], ["break-image"]],
        },
        {
            "name": "hostile",
            "routes": {
                **base,
                "/v1/landmarks": hostile_catalogue,
                "/v1/identify": hostile,
                "/v1/ask": hostile,
            },
            "steps": [CHOOSE, ["identify"], ["ask", MARKUP], ["cite", "V1"]],
        },
        {
            "name": "unavailable",
            "routes": {
                "/v1/limits": base["/v1/limits"],
                "/v1/version": {"status": 503, "body": refused_service.json()},
                "/v1/landmarks": {"status": 503, "body": refused_service.json()},
            },
            "steps": [CHOOSE, ["identify"], ["ask", "anything"]],
        },
        {"name": "no-server", "routes": {}, "steps": [CHOOSE, ["identify"]]},
        {
            "name": "refused-files",
            "routes": {**base, "/v1/identify": identified},
            "steps": [
                ["choose", {"name": "IMG_2041.HEIC", "type": "", "size": 5000}],
                ["snapshot", "heic"],
                ["choose", {"name": "moving.gif", "type": "image/gif", "size": 5000}],
                ["snapshot", "gif"],
                [
                    "choose",
                    {"name": "big.jpg", "type": "image/jpeg", "size": world.settings.max_image_bytes + 1},
                ],
                ["snapshot", "large"],
                ["choose", {"name": "empty.jpg", "type": "image/jpeg", "size": 0}],
                ["snapshot", "empty"],
                ["identify"],
                ["ask", "anything"],
            ],
        },
        {"name": "persisted", "routes": persisted, "steps": []},
        {
            "name": "reset",
            "routes": {**base, "/v1/identify": identified, "/v1/ask": answered},
            "steps": [
                ["drop", PHOTO],
                ["identify"],
                ["ask", "When was it built?"],
                ["snapshot", "full"],
                ["reset"],
            ],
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
    found = {report["name"]: report for report in json.loads(completed.stdout)}
    assert set(found) == {scenario["name"] for scenario in scenarios}
    for report in found.values():
        assert report["error"] is None, (report["name"], report["error"])
    found["_names"] = {key: value["name_en"] for key, value in names.items()}
    found["_sites"] = {key: value["site"]["name_en"] for key, value in names.items()}
    found["_bodies"] = {
        "identified": identified["body"],
        "answered": answered["body"],
        "limits": base["/v1/limits"]["body"],
    }
    found["_details"] = {
        "question": refused_question["body"]["detail"],
        "image": refused_image["body"]["detail"],
        "unavailable": refused_service.json()["detail"],
    }
    return found


def _end(reports: dict[str, dict[str, Any]], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


def _all_names(reports: dict[str, dict[str, Any]]) -> list[str]:
    return list(reports["_names"].values())


# ----- opening and choosing -------------------------------------------------------------------------------


def test_the_page_opens_from_the_service_and_waits_for_a_photograph(
    reports: dict[str, dict[str, Any]],
) -> None:
    opened = _end(reports, "known", "opened")
    assert opened["service"] == {"state": "ready", "text": "Ready · 4 landmarks supported"}
    assert opened["upload"]["hint"] == "JPEG, PNG or WebP · up to 391 KB"
    assert opened["coverage"]["summary"].startswith("This server recognises 4 landmarks")
    assert "have not been audited by a person" in opened["coverage"]["summary"]
    assert (
        len(opened["coverage"]["items"]) == 4 and "3 reference photographs" in opened["coverage"]["items"][0]
    )
    assert "fake:colour-quadrants" in opened["versions"] and "v1 (1.1.0)" in opened["versions"]
    assert opened["upload"]["identify_disabled"] and opened["upload"]["ask_disabled"]
    assert all(opened["upload"]["chips_disabled"]) and opened["upload"]["question_disabled"]
    # The page's own words first (the English catalog, tourism product T1), then the service.
    assert [request["address"] for request in opened["requests"]] == [
        "/static/locales/en.json",
        "/v1/limits",
        "/v1/version",
        "/v1/landmarks",
    ]
    chosen = _end(reports, "known", "chosen")
    assert chosen["upload"]["preview"] and chosen["upload"]["caption"] == f"{PHOTO['name']} · 1 KB"
    assert not chosen["upload"]["identify_disabled"] and not chosen["upload"]["ask_disabled"]
    assert chosen["requests"] == opened["requests"], "choosing a photograph sends nothing"


def test_files_the_service_would_refuse_are_refused_before_anything_is_sent(
    reports: dict[str, dict[str, Any]],
) -> None:
    expected = {
        "heic": "HEIC photographs are not accepted yet.",
        "gif": "That file type is not accepted.",
        "large": "The limit is 391 KB.",
        "empty": "That file is empty.",
    }
    for at, sentence in expected.items():
        state = _end(reports, "refused-files", at)
        assert sentence in state["upload"]["error"], at
        assert (
            state["upload"]["identify_disabled"]
            and state["upload"]["ask_disabled"]
            and not state["upload"]["preview"]
        )
    end = _end(reports, "refused-files")
    assert {request["address"] for request in end["requests"]} == {
        "/static/locales/en.json",
        "/v1/limits",
        "/v1/version",
        "/v1/landmarks",
    }
    assert end["result"]["body"] is None and end["answer"]["body"] is None


# ----- identified -----------------------------------------------------------------------------------------


def test_an_identified_photograph_is_named_with_its_score_and_its_limits(
    reports: dict[str, dict[str, Any]],
) -> None:
    state = _end(reports, "known", "identified")
    result = state["result"]
    assert result["heading"] == reports["_names"][SPHINX] and result["pills"] == ["Identified"]
    assert result["placeholder"] is None and result["error"] is None and not result["loading"]
    assert "This is a similarity score, not a probability." in result["body"]
    assert "A landmark is named at 0.50 or more" in result["body"]
    assert any("Limited coverage" in callout and "4 landmarks" in callout for callout in result["callouts"])
    assert not any("Weak match" in callout for callout in result["callouts"])
    assert state["styles"] and all(set(style) <= {"width", "insetInlineStart"} for style in state["styles"])
    sent = state["requests"][-1]
    assert (sent["address"], sent["method"], sent["fields"]) == ("/v1/identify", "POST", ["image"])
    assert (
        sent["image_name"] == "photograph" and sent["image_bytes"] == PHOTO["size"]
    )  # not the visitor's file name
    evidence = state["evidence"]
    assert evidence["placeholder"] is None and evidence["visual"] and evidence["text"] == []
    assert len(evidence["visual"]) == len(reports["_bodies"]["identified"]["visual_evidence"])
    for index, card in enumerate(evidence["visual"]):
        assert card["label"] == f"Photograph {index + 1}" and card["id"] is None
        assert card["image"].startswith("/v1/evidence/images/img_")
        assert (
            "Synthetic Photographer" in card["text"]
            and "License: CC-BY-SA-4.0. Shown reduced in size." in card["text"]
        )
        assert card["links"] == [f"https://example.invalid/photo/{card['image'].rsplit('/', 1)[1]}"]
    assert state["answer"]["body"] is None and state["answer"]["placeholder"]


def test_an_answer_shows_each_statement_with_its_citations_and_checks(
    reports: dict[str, dict[str, Any]],
) -> None:
    state = _end(reports, "known", "answered")
    sent = state["requests"][-1]
    assert (sent["address"], sent["fields"], sent["question"]) == (
        "/v1/ask",
        ["image", "question"],
        "When was it built?",
    )
    assert sent["image_name"] == "photograph"
    answer = state["answer"]
    served = reports["_bodies"]["answered"]["answer"]
    assert answer["pills"] == ["Answered from the sources"] and "“When was it built?”" in answer["body"]
    assert len(answer["claims"]) == len(served["sentences"]) >= 3
    labels = {citation["label"] for citation in served["citations"]}
    for claim, sentence in zip(answer["claims"], served["sentences"], strict=True):
        assert claim["cites"] and set(claim["cites"]) <= labels
        assert "[" not in claim["text"].replace("".join(f"{label}" for label in claim["cites"]), "")
        for label in claim["cites"]:
            assert f"[{label}]" in sentence  # a citation button stands where the sentence carries the label
        assert len(claim["checks"]) == 6
    quoted = next(claim for claim in answer["claims"] if "Quoted from a source" in claim["tags"])
    assert "1477" in quoted["text"] and quoted["cites"] == ["T1"]
    assert any(
        check.endswith("passed") and check.startswith("Quotation is word for word")
        for check in quoted["checks"]
    )
    shown = next(claim for claim in answer["claims"] if "Identification from the photograph" in claim["tags"])
    # the service reports that check as passed for a statement that quotes nothing; the page says so
    assert any(check.endswith("passed (nothing is quoted)") for check in shown["checks"])
    assert "No person has reviewed this answer" in answer["body"]
    assert "do not establish that the statement is true" in " ".join(answer["details"])
    # the recognition result is still there, and the evidence carries the citation labels
    assert state["result"]["heading"] == reports["_names"][SPHINX]
    visual, text = state["evidence"]["visual"], state["evidence"]["text"]
    assert [card["id"] for card in visual] == [f"evidence-V{n}" for n in range(1, len(visual) + 1)]
    assert text[0]["id"] == "evidence-T1" and text[0]["label"] == "T1"
    assert all(link.startswith("https://") for card in text for link in card["links"])
    end = _end(reports, "known")
    assert end["highlighted"] == ["evidence-T1"]


def test_the_example_questions_ask_the_service(reports: dict[str, dict[str, Any]]) -> None:
    overview = _end(reports, "chips", "overview")
    sent = overview["requests"][-1]
    assert (sent["address"], sent["fields"], sent["question"]) == ("/v1/ask", ["image"], None)
    assert (
        "Overview" in overview["answer"]["body"]
        and overview["result"]["heading"] == reports["_names"][SPHINX]
    )
    asked = _end(reports, "chips")["requests"][-1]
    assert (asked["address"], asked["question"]) == ("/v1/ask", "When was it built?")


def test_a_weak_match_and_a_site_level_match_are_shown_as_such(reports: dict[str, dict[str, Any]]) -> None:
    weak = _end(reports, "weak")["result"]
    assert weak["pills"] == ["Identified · weak match"]
    assert any(callout.startswith("Weak match") and "uncertain" in callout for callout in weak["callouts"])
    site = _end(reports, "site-level")["result"]
    # headed by the site the catalogue names for the landmark, not by the monument
    assert site["heading"] == reports["_sites"][SPHINX] != reports["_names"][SPHINX]
    assert reports["_names"][SPHINX] not in site["body"].split("Similarity")[0]
    assert any(callout.startswith("Site-level match") for callout in site["callouts"])


# ----- unknown --------------------------------------------------------------------------------------------


def test_an_unknown_photograph_is_never_given_a_name(reports: dict[str, dict[str, Any]]) -> None:
    for at in ("identified", "end"):
        state = _end(reports, "unknown", at)
        result = state["result"]
        assert result["heading"] == "Unknown" and result["pills"] == ["Not identified"]
        for name in _all_names(reports):
            assert name not in result["body"], f"{name} is shown for an unknown photograph"
        assert (
            "landmark is named" in result["body"]
        )  # "no landmark is named" or "no single landmark is named"
        assert "Closest candidates (diagnostic, not an identification)" in result["body"]
        # the candidates exist only inside the collapsed block
        assert len(result["details"]) == 1 and any(
            name in result["details"][0] for name in _all_names(reports)
        )
        assert (
            state["evidence"]["visual"] == []
            and state["evidence"]["text"] == []
            and not state["evidence"]["shown"]
        )
        assert (
            state["evidence"]["placeholder"]
            == "No evidence is shown for a photograph that was not identified."
        )
    answer = _end(reports, "unknown")["answer"]
    assert answer["pills"] == ["Not answered"] and answer["claims"] == []
    assert "does not answer questions about a photograph it could not identify" in answer["body"]
    for name in _all_names(reports):
        assert name not in answer["body"]


def test_a_score_on_the_threshold_is_not_printed_as_the_threshold(reports: dict[str, dict[str, Any]]) -> None:
    result = _end(reports, "tie")["result"]
    assert result["heading"] == "Unknown"
    block = result["details"][0]
    assert "0.4999999" in block and "A landmark is named at 0.5000000 or more" in block


# ----- failures -------------------------------------------------------------------------------------------


def test_a_refused_question_leaves_the_recognition_result_in_place(
    reports: dict[str, dict[str, Any]],
) -> None:
    state = _end(reports, "refused-question")
    assert (
        state["answer"]["error"] == reports["_details"]["question"] == "The question exceeds 500 characters."
    )
    assert state["answer"]["body"] is None and not state["answer"]["loading"]
    assert state["result"]["heading"] == reports["_names"][SPHINX], (
        "the result was wiped by a refused question"
    )
    assert state["result"]["error"] is None and not state["result"]["loading"]
    assert state["evidence"]["visual"], "the evidence of the identification stays as well"
    assert not state["upload"]["ask_disabled"] and not state["upload"]["identify_disabled"]
    first = _end(reports, "refused-question-first")
    assert first["answer"]["error"] == "The question exceeds 500 characters."
    assert (
        first["result"]["body"] is None
        and first["result"]["error"] is None
        and not first["result"]["loading"]
    )
    assert first["result"]["placeholder"] == "The result appears here once you identify a photograph."


def test_an_answer_the_page_cannot_display_is_said_to_be_that(reports: dict[str, dict[str, Any]]) -> None:
    state = _end(reports, "unreadable-identify")
    assert state["result"]["error"] == PAGE_ERROR and state["result"]["body"] is None
    assert state["result"]["placeholder"] is None and not state["result"]["loading"]
    assert not state["upload"]["identify_disabled"], "the visitor can try again"
    partly = _end(reports, "unreadable-answer")
    assert partly["answer"]["error"] == PAGE_ERROR and partly["answer"]["body"] is None
    assert partly["result"]["heading"] == reports["_names"][SPHINX] and partly["result"]["error"] is None
    garbled = _end(reports, "not-json")
    assert garbled["result"]["error"] == "The service sent an answer this page could not read."


def test_refusals_and_outages_are_shown_in_the_words_of_the_service(
    reports: dict[str, dict[str, Any]],
) -> None:
    refused = _end(reports, "refused-image")
    assert refused["result"]["error"] == reports["_details"]["image"] and refused["result"]["body"] is None
    assert refused["evidence"]["visual"] == [] and not refused["upload"]["identify_disabled"]
    lost = _end(reports, "unreachable")
    assert lost["result"]["error"].startswith("The server could not be reached.")
    down = _end(reports, "unavailable")
    assert down["service"] == {"state": "unavailable", "text": "Recognition is not set up"}
    assert reports["_details"]["unavailable"] in down["result"]["placeholder"]
    assert (
        down["upload"]["identify_disabled"]
        and down["upload"]["ask_disabled"]
        and down["upload"]["question_disabled"]
    )
    assert not [request for request in down["requests"] if request["method"] == "POST"]
    nothing = _end(reports, "no-server")
    assert nothing["service"]["state"] == "unavailable" and nothing["upload"]["identify_disabled"]
    assert not [request for request in nothing["requests"] if request["method"] == "POST"]


# ----- evidence without copies, privacy, reset ------------------------------------------------------------


def test_evidence_without_a_served_copy_is_a_link_with_its_license(
    reports: dict[str, dict[str, Any]],
) -> None:
    for name in ("links-only", "broken-thumbnails"):
        cards = _end(reports, name)["evidence"]["visual"]
        assert cards
        for card in cards:
            assert "No preview is served for this photograph. Use the source link." in card["text"]
            assert (
                card["links"] and "Synthetic Photographer" in card["text"] and "CC-BY-SA-4.0" in card["text"]
            )
    assert all(card["image"] is None for card in _end(reports, "links-only")["evidence"]["visual"])
    assert "Shown reduced in size" not in " ".join(
        card["text"] for card in _end(reports, "links-only")["evidence"]["visual"]
    )


def test_the_privacy_sentence_follows_what_the_service_reports(reports: dict[str, dict[str, Any]]) -> None:
    assert reports["_bodies"]["limits"]["images_persisted"] is False
    usual = _end(reports, "known", "opened")["upload"]["privacy"]
    assert usual == "Your photograph is sent only to this server, analysed in memory and not stored."
    kept = _end(reports, "persisted")["upload"]["privacy"]
    assert "not stored" not in kept and "keep uploaded photographs" in kept


def test_starting_over_clears_everything(reports: dict[str, dict[str, Any]]) -> None:
    full = _end(reports, "reset", "full")
    assert full["upload"]["preview"] and full["result"]["heading"] and full["answer"]["claims"]
    cleared = _end(reports, "reset")
    assert not cleared["upload"]["preview"] and cleared["upload"]["identify_disabled"]
    assert cleared["result"]["body"] is None and cleared["answer"]["body"] is None
    assert (
        cleared["result"]["placeholder"]
        and cleared["answer"]["placeholder"]
        and cleared["evidence"]["placeholder"]
    )
    assert cleared["evidence"]["visual"] == [] and cleared["evidence"]["text"] == []


# ----- hostile text ---------------------------------------------------------------------------------------


def test_text_from_the_service_never_becomes_markup_or_a_link(reports: dict[str, dict[str, Any]]) -> None:
    for name, report in reports.items():
        if name.startswith("_"):
            continue
        for at, state in report["snapshots"].items():
            assert state["forbidden"] == [], (name, at, state["forbidden"])
            for link in state["links"]:
                assert link["href"].startswith(("https://", "http://")), (name, link)
                assert link["rel"] == "noopener noreferrer"
            for image in state["images"]:
                assert image.startswith("/v1/evidence/images/"), (name, image)
    state = _end(reports, "hostile")
    assert state["links"] == [] and state["images"] == [], (
        "a hostile address became a link or an image source"
    )
    # the hostile strings are on the page, as the text they are
    for part in (state["result"]["everything"], state["answer"]["everything"]):
        assert MARKUP in part
    assert all(MARKUP in card["text"] for card in state["evidence"]["visual"] + state["evidence"]["text"])
    assert MARKUP in " ".join(state["coverage"]["items"])
    # citation buttons are made only for labels the answer really carries
    cites = {label for claim in state["answer"]["claims"] for label in claim["cites"]}
    served = {citation["label"] for citation in reports["_bodies"]["answered"]["answer"]["citations"]}
    assert cites and cites <= served and "V9" not in cites
    assert all("[<b>]" in claim["text"] and "[V9]" in claim["text"] for claim in state["answer"]["claims"])
    assert _end(reports, "known", "chosen")["upload"]["caption"].startswith(f"holiday {MARKUP}.jpg")
