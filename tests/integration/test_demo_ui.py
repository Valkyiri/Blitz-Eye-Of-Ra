"""The demonstration page (Milestone 10): it is served by the application, it is self-contained, it treats
what the service returns as text, it states the research status as recorded, and the calls it makes work end
to end against the API. The service is SYNTHETIC (no model, no real photograph); the page script itself is
exercised in a browser during the milestone's verification, not here.
"""

from __future__ import annotations

import json
import re
import tomllib
from fnmatch import fnmatch
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import api_errors, web_ui
from eye_of_ra.interfaces.api import RESEARCH_NOTICE
from tests import fakes
from tests.api_world import ApiWorld, build_world, image_part
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integration
SPHINX = "lm_great_sphinx"
GATE3_RESULT = REPO_ROOT / "reports" / "milestone_09_gate3_eval.json"
SECTIONS = ("upload", "result", "ask", "evidence", "disclosure")
# CLAUDE.md: these statuses are carried unchanged into every interface text.
STATUSES = (
    ("Gate 3", "NOT PASSED"),
    ("AC-1", "PARTLY MET"),
    ("AC-4", "NOT MET"),
    ("AC-10, AC-11, AC-12 and AC-14", "DELEGATED / PENDING"),
    ("Gate B", "OPEN"),
    ("Gate 2's independent evaluation", "OPEN"),
)


class _Page(HTMLParser):
    """Collects what the tests look at: ids, resource references, visible text and inline script or style."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.references: list[tuple[str, str, str]] = []
        self.inline_handlers: list[str] = []
        self.inline_blocks: list[str] = []
        self.text: list[str] = []
        self._open: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open.append(tag)
        values = {name: value or "" for name, value in attrs}
        if "id" in values:
            self.ids.append(values["id"])
        for name in ("src", "href", "action", "srcset", "data", "poster"):
            if name in values:
                self.references.append((tag, name, values[name]))
        self.inline_handlers.extend(name for name in values if name.startswith("on") or name == "style")
        if tag in {"script", "style"} and "src" not in values:
            self.inline_blocks.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self._open:
            self._open.reverse()
            self._open.remove(tag)
            self._open.reverse()

    def handle_data(self, data: str) -> None:
        if not {"script", "style"} & set(self._open):
            self.text.append(data)

    @property
    def visible(self) -> str:
        return " ".join(" ".join(self.text).split())


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> ApiWorld:
    return build_world(tmp_path, registry)


@pytest.fixture
def page(world: ApiWorld) -> _Page:
    response = world.client.get("/")
    assert response.status_code == 200 and response.headers["content-type"] == "text/html; charset=utf-8"
    parsed = _Page()
    parsed.feed(response.text)
    return parsed


def _asset(name: str) -> str:
    return (web_ui.STATIC_DIR / name).read_text(encoding="utf-8")


# ----- the page and its assets are served ----------------------------------------------------------------


def test_the_page_is_served_with_its_five_sections(world: ApiWorld, page: _Page) -> None:
    assert len(page.ids) == len(set(page.ids)), "duplicate element ids"
    for section in SECTIONS:
        assert section in page.ids and f"{section}-title" in page.ids
    for needed in ("file-input", "identify-button", "question-input", "ask-button", "preview-image"):
        assert needed in page.ids
    assert world.client.get("/").headers["cache-control"] == "no-cache"
    assert world.client.get("/index.html").status_code == 404  # one address for the page


def test_assets_are_served_by_name_and_nothing_else_is(world: ApiWorld) -> None:
    for name, media_type in web_ui.ASSETS.items():
        response = world.client.get(f"/static/{name}")
        assert response.status_code == 200 and response.headers["content-type"] == media_type
        assert response.content == (web_ui.STATIC_DIR / name).read_bytes()
        assert response.headers["x-content-type-options"] == "nosniff"
    for path in (
        "/static/index.html",
        "/static/missing.js",
        "/static/..%2Fapi.py",
        "/static/%2e%2e%2fapi.py",
        "/static/..%5Capi.py",
        "/static/app.js/../../api.py",
        "/static/",
    ):
        response = world.client.get(path)
        assert response.status_code == 404, path
        assert response.json()["code"] == api_errors.NOT_FOUND and "def " not in response.text


def test_the_package_ships_the_page_files() -> None:
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = project["tool"]["setuptools"]["package-data"]["eye_of_ra"]
    package = web_ui.STATIC_DIR.parents[1]
    shipped = sorted(path.name for path in web_ui.STATIC_DIR.iterdir() if path.is_file())
    # the tourist page, since T5 the partner portal's page and since T6 the guest guide's page (each with its
    # served assets)
    assert shipped == sorted([web_ui.INDEX_FILE, web_ui.PORTAL_FILE, web_ui.GUIDE_FILE, *web_ui.ASSETS])
    for name in shipped:
        relative = (web_ui.STATIC_DIR / name).relative_to(package).as_posix()
        assert any(fnmatch(relative, pattern) for pattern in patterns), f"{relative} is not packaged"
    # D-008: no image file is part of the page; the mark and the icons are markup inside the document
    assert not [
        name for name in shipped if Path(name).suffix.lower() in {".png", ".jpg", ".svg", ".ico", ".webp"}
    ]


def test_the_translation_catalogs_are_served_by_name_and_nothing_else_is(world: ApiWorld) -> None:
    # tourism product T1: the four catalogs and the localized names, as JSON, from a fixed list
    on_disk = sorted(path.name for path in web_ui.LOCALES_DIR.iterdir() if path.is_file())
    assert on_disk == sorted(web_ui.LOCALE_FILES), (
        "a file in static/locales that is not served, or the reverse"
    )
    # T5: the partner portal's catalogs, in their own folder, from their own fixed list
    folders = sorted(path.name for path in web_ui.LOCALES_DIR.iterdir() if path.is_dir())
    assert folders == ["guide", "portal"]  # T6: the guest guide's catalogs, in their own folder too
    portal_files = sorted(path.name for path in web_ui.PORTAL_LOCALES_DIR.iterdir())
    assert portal_files == sorted(web_ui.PORTAL_LOCALE_FILES)
    for name in web_ui.PORTAL_LOCALE_FILES:
        response = world.client.get(f"/static/locales/portal/{name}")
        assert (
            response.status_code == 200
            and response.content == (web_ui.PORTAL_LOCALES_DIR / name).read_bytes()
        )
    for path in (
        "/static/locales/portal/de.json",
        "/static/locales/portal/..%2Fen.json",
        "/static/locales/portal/",
    ):
        assert world.client.get(path).status_code == 404, path
    for name in web_ui.LOCALE_FILES:
        response = world.client.get(f"/static/locales/{name}")
        assert response.status_code == 200, name
        assert response.headers["content-type"] == "application/json; charset=utf-8"
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.content == (web_ui.LOCALES_DIR / name).read_bytes()
    for path in (
        "/static/locales/de.json",
        "/static/locales/EN.json",
        "/static/locales/en.json.bak",
        "/static/locales/en",
        "/static/locales/..%2Fapp.js",
        "/static/locales/%2e%2e%2f%2e%2e%2fapi.py",
        "/static/locales/..%5C..%5Capi.py",
        "/static/locales/en.json/../../../web_ui.py",
        "/static/locales/",
        "/static/locales",
    ):
        response = world.client.get(path)
        assert response.status_code == 404, path
        assert response.json()["code"] == api_errors.NOT_FOUND and "def " not in response.text


def test_the_package_ships_the_translation_catalogs() -> None:
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = project["tool"]["setuptools"]["package-data"]["eye_of_ra"]
    package = web_ui.STATIC_DIR.parents[1]
    for name in web_ui.LOCALE_FILES:
        relative = (web_ui.LOCALES_DIR / name).relative_to(package).as_posix()
        assert any(fnmatch(relative, pattern) for pattern in patterns), f"{relative} is not packaged"


def test_the_catalogs_name_no_address_and_hold_no_markup() -> None:
    for name in web_ui.LOCALE_FILES:
        text = (web_ui.LOCALES_DIR / name).read_text(encoding="utf-8")
        assert not re.search(r"https?://|//[a-z]|www\.", text), f"{name} names an address"
        assert "<" not in text and ">" not in text, f"{name} holds markup"


class _Selector(HTMLParser):
    """The language selector: its label, its options and their languages."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.label_for: str | None = None
        self.select: dict[str, str] = {}
        self.options: list[dict[str, str]] = []
        self.texts: list[str] = []
        self.root: dict[str, str] = {}
        self._in_option = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "html":
            self.root = values
        if tag == "label" and values.get("for") == "language-select":
            self.label_for = values["for"]
        if tag == "select" and values.get("id") == "language-select":
            self.select = values
        if tag == "option":
            self.options.append(values)
            self._in_option = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "option":
            self._in_option = False

    def handle_data(self, data: str) -> None:
        if self._in_option:
            self.texts.append(data.strip())


def test_the_language_selector_is_labelled_and_names_each_language_in_itself() -> None:
    from eye_of_ra.adapters.locale_files import read_catalogs  # noqa: PLC0415 - only this test reads them

    selector = _Selector()
    selector.feed(_asset(web_ui.INDEX_FILE))
    assert selector.root == {"lang": "en", "dir": "ltr"}
    assert selector.label_for == "language-select" and selector.select.get("name") == "lang"
    catalogs = {locale.value: catalog for locale, catalog in read_catalogs(web_ui.LOCALES_DIR).items()}
    assert [option["value"] for option in selector.options] == ["en", "fr", "es", "ar"]
    for option, text in zip(selector.options, selector.texts, strict=True):
        catalog = catalogs[option["value"]]
        # each language is offered in its own name, marked as written in that language and direction
        assert option["lang"] == option["value"] and text == catalog.native_name
        assert option.get("dir", "ltr") == catalog.direction


def test_the_stylesheet_lays_out_by_logical_direction() -> None:
    css = _asset("app.css")
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S))
    physical = re.compile(
        r"(?:^|;)\s*(?:(?:margin|padding|border)-(?:left|right)[a-z-]*|left|right|float|clear)\s*:"
        r"|text-align\s*:\s*(?:left|right)"
    )
    # documented exception: an Arabic or English name beside a name in the other script sits at the physical
    # side, and right-to-left pages mirror it
    allowed = {
        ".coverage-name-ar",
        ".coverage-name-alt",
        'html[dir="rtl"] .coverage-name-ar,\nhtml[dir="rtl"] .coverage-name-alt',
    }
    for selector, body in rules:
        if physical.search(body):
            assert selector.strip() in allowed, f"{selector.strip()} uses a physical left or right"
    assert 'html[dir="rtl"] .meter-fill' in css and "to left" in css, (
        "the meter fills from the start of the line"
    )
    assert re.search(r'html\[lang="ar"\]\s*\{[^}]*--sans:\s*var\(--arabic\)', css)
    assert re.search(r'html\[lang="ar"\] :not\(:lang\(en\)\)\s*\{[^}]*letter-spacing:\s*normal', css)
    assert "inset-inline-start" in css and "margin-inline-start" in css


# ----- self-contained and safe with untrusted text -------------------------------------------------------


def test_the_page_loads_nothing_from_elsewhere(page: _Page) -> None:
    loaded = [
        (tag, value) for tag, name, value in page.references if tag in {"script", "link", "img", "iframe"}
    ]
    assert ("script", "/static/app.js") in loaded and ("link", "/static/app.css") in loaded
    for tag, value in loaded:
        assert value.startswith(("/static/", "data:image/svg+xml,")), (tag, value)
    links = [value for tag, _name, value in page.references if tag == "a"]
    assert links and all(value.startswith(("#", "/v1/")) for value in links)
    # the content security policy forbids inline script and style; the page must not rely on either
    assert page.inline_blocks == [] and page.inline_handlers == []
    for name in web_ui.ASSETS:
        text = _asset(name)
        assert not re.search(r"https?://", text), f"{name} names an external address"
        assert "@import" not in text and "url(" not in text


def test_the_script_only_ever_writes_text_into_the_page() -> None:
    script = _asset("app.js")
    for forbidden in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
        "DOMParser",
        "srcdoc",
        "javascript:",
        "localStorage",
        "sessionStorage",
        "document.cookie",
    ):
        assert forbidden not in script, f"the page script uses {forbidden}"
    assert "textContent" in script and 'rel: "noopener noreferrer"' in script
    # links are made only from http(s) addresses, thumbnails only from this service's evidence path
    assert 'parsed.protocol === "https:" || parsed.protocol === "http:"' in script
    assert "item.thumbnail_url.startsWith(THUMBNAIL_PREFIX)" in script
    # the name of the photograph on the visitor's device is not sent
    assert 'form.append("image", state.file, "photograph")' in script


def test_every_address_the_script_calls_is_in_the_contract(world: ApiWorld) -> None:
    script = _asset("app.js")
    called = set(re.findall(r'"(/v1/[a-z/]+)"', script))
    documented = set(world.client.get("/v1/openapi.json").json()["paths"])
    assert called == {
        "/v1/limits",
        "/v1/version",
        "/v1/landmarks",
        "/v1/identify",
        "/v1/ask",
        "/v1/evidence/images/",
        "/v1/landmarks/",
    }
    for path in called - {"/v1/evidence/images/", "/v1/landmarks/"}:
        assert path in documented
    assert "/v1/evidence/images/{image_id}" in documented
    # T4: a landmark's sources, asked for by an id the catalogue listed (checked before the call)
    assert "/v1/landmarks/{landmark_id}" in documented
    # every code the service can send has a readable detail, which is what the page shows
    assert "body.detail" in script and "body.code" in script


# ----- what the page states ------------------------------------------------------------------------------


def test_the_research_notice_is_shown_word_for_word(page: _Page) -> None:
    # In English under the masthead and in the disclosure section, marked as English so that every language
    # shows it word for word; twice more as the source text of its translations, which are hidden in English
    assert page.visible.count(RESEARCH_NOTICE) == 4
    html = _asset(web_ui.INDEX_FILE)
    for element in (
        'id="research-notice-text" lang="en" dir="ltr">',
        'id="disclosure-lead" lang="en" dir="ltr">',
    ):
        assert f"{element}{RESEARCH_NOTICE}<" in html, element
    assert html.count(f'data-i18n="notice.text" hidden>{RESEARCH_NOTICE}<') == 2
    assert "research-notice" in page.ids
    lowered = page.visible.lower()
    for claim in ("human-verified", "verified by experts", "100%", "guaranteed", "always correct"):
        assert claim not in lowered
    assert "No answer has been reviewed by a person" in page.visible
    assert "not a probability" in lowered and "not stored" in lowered


def test_the_recorded_statuses_are_carried_unchanged(page: _Page) -> None:
    for name, status in STATUSES:
        match = re.search(re.escape(name) + r"[^.]{0,60}?" + re.escape(status), page.visible)
        assert match, f"status of {name} is not shown as {status}"
    assert "Gate 3 (research validation) NOT PASSED" in page.visible
    assert "passed" not in page.visible.replace("NOT PASSED", "").lower()  # nothing is declared passed
    assert "AC-4 (unknown-landmark detection) NOT MET" in page.visible
    # the same words as the working agreement of the repository (letter case aside)
    agreement = " ".join((REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8").lower().split())
    for name, status in STATUSES:
        assert f"{name} {status}".lower() in agreement, f"CLAUDE.md does not state {name} {status}"
    # Gate B is open for two reasons and the page names both
    assert "Gate B (dataset: label audit and spread of photographers) OPEN" in page.visible


def test_the_numbers_on_the_page_are_those_of_the_committed_result(page: _Page) -> None:
    result = json.loads(GATE3_RESULT.read_text(encoding="utf-8"))
    open_set = result["recognition"]["variants"]["production"]["open_set"]
    rejected, near, far = (
        open_set["false_rejection_rate"],
        open_set["near_false_acceptance_rate"],
        open_set["far_false_acceptance_rate"],
    )
    sentence = (
        f"rejected {rejected['count']} of {rejected['n']} photographs of supported landmarks, accepted "
        f"{near['count']} of {near['n']} photographs of lookalike monuments as a supported landmark, and "
        f"accepted {far['count']} of {far['n']} unrelated photographs"
    )
    assert sentence in page.visible
    assert (rejected["count"], rejected["n"], near["count"], near["n"], far["count"], far["n"]) == (
        16,
        91,
        31,
        124,
        0,
        143,
    )


# ----- the calls of the page, end to end -----------------------------------------------------------------


def _start(world: ApiWorld) -> tuple[dict[str, Any], dict[str, Any], dict[str, dict[str, Any]]]:
    """What the page does when it opens: limits, versions, catalogue."""
    limits = world.client.get("/v1/limits").json()
    versions = world.client.get("/v1/version").json()
    catalogue = world.client.get("/v1/landmarks").json()
    return limits, versions, {item["id"]: item for item in catalogue["landmarks"]}


def test_identify_then_ask_gives_the_page_everything_it_shows(world: ApiWorld) -> None:
    limits, versions, landmarks = _start(world)
    assert set(limits["allowed_image_types"]) == {"image/jpeg", "image/png", "image/webp"}
    assert versions["recognizer"] and isinstance(versions["threshold"], float) and versions["contract"]
    photograph = fakes.landmark_jpeg(SPHINX, 51)
    assert len(photograph) <= limits["max_image_bytes"]

    identify = world.client.post("/v1/identify", files=image_part(photograph))
    assert identify.status_code == 200
    result = identify.json()
    decision = result["decision"]
    assert decision["status"] == "identified"
    top = decision["hypotheses"][0]
    shown = landmarks[top["landmark_id"]]  # the page names the landmark from the catalogue
    assert shown["name_en"] and shown["name_ar"] and shown["site"]["name_en"] and shown["region"]["name_en"]
    assert 0.0 <= top["score"] <= 1.0 and top["score"] >= versions["threshold"]
    for item in result["visual_evidence"]:
        assert item["landmark_id"] == top["landmark_id"] and item["license"] and item["source_url"]
        assert world.client.get(item["thumbnail_url"]).status_code == 200

    ask = world.client.post("/v1/ask", files=image_part(photograph), data={"question": "When was it built?"})
    assert ask.status_code == 200
    body = ask.json()
    answer = body["answer"]
    assert body["decision"] == decision  # asking does not change what was identified
    assert answer["status"] in {"answered", "qualified"} and answer["abstained"] is False
    assert len(answer["claims"]) == len(answer["sentences"]) >= 3
    statement = next(claim for claim in answer["claims"] if claim["kind"] == "source_statement")
    passages = {item["chunk_id"]: item for item in body["text_evidence"]}
    cited = passages[statement["evidence_ids"][0]]
    assert statement["quote"] in cited["text"] and "1477" in statement["quote"]
    assert cited["attribution_text"] and cited["license"] and cited["source_url"].startswith("https://")
    assert set(statement["verification"]) == {
        "citation_validity",
        "verbatim_integrity",
        "entity_scope",
        "question_relevance",
        "temporal_support",
        "factual_support",
        "outcome",
        "reason",
    }
    labels = {citation["label"] for citation in answer["citations"]}
    for sentence in answer["sentences"]:
        assert set(re.findall(r"\[([VT]\d+)\]", sentence)) <= labels

    overview = world.client.post("/v1/ask", files=image_part(photograph)).json()["answer"]
    assert overview["question_intent"] == "overview" and overview["sentences"]
    unanswered = world.client.post(
        "/v1/ask", files=image_part(photograph), data={"question": "Who painted the ceiling?"}
    ).json()["answer"]
    assert unanswered["status"] == "unanswered"
    assert "question_unanswered" in [notice["code"] for notice in unanswered["notices"]]


def test_an_unknown_photograph_gives_the_page_nothing_to_name(world: ApiWorld) -> None:
    _limits, _versions, landmarks = _start(world)
    photograph = fakes.distractor_jpeg(3)
    result = world.client.post("/v1/identify", files=image_part(photograph)).json()
    assert result["decision"]["status"] == "unknown" and result["decision"]["reason"] in {
        "low_similarity",
        "low_margin",
    }
    assert result["visual_evidence"] == []
    # candidates are diagnostics the page shows collapsed; each can still be named from the catalogue
    assert all(hypothesis["landmark_id"] in landmarks for hypothesis in result["decision"]["hypotheses"])
    body = world.client.post(
        "/v1/ask", files=image_part(photograph), data={"question": "What is this?"}
    ).json()
    assert body["answer"]["status"] == "abstained" and body["answer"]["sentences"] == []
    assert body["text_evidence"] == [] and body["visual_evidence"] == []


def test_a_refused_upload_gives_the_page_a_sentence_to_show(world: ApiWorld) -> None:
    for payload, status in ((b"not a photograph", 400), (b"GIF89a" + bytes(40), 415)):
        response = world.client.post("/v1/identify", files=image_part(payload))
        assert response.status_code == status
        body = response.json()
        assert body["detail"].endswith(".") and len(body["detail"]) < 200 and "JPEG" in body["detail"]
