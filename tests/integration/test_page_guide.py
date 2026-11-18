"""The guest guide page (tourism product T6): ``static/guide.js`` runs unmodified under Node.js
(``tests/js/page_harness.js``, ``"snapshot": "guide"``) against answers of the SYNTHETIC portal service
(``tests/portal_world.py``, ``tests/guide_world.py``), taken from real requests. SYNTHETIC edits (hostile
text, refusals) are labelled. Asserted: nothing about counting is sent before the guest agrees, or after the
guest declines or stops it; what is sent is the event alone, once; the organisation's words stay text and
are labelled; unavailable and invalid guides are said so in every language; Arabic is right to left.
Skipped without Node.js."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.locale_files import read_catalogs
from eye_of_ra.domain.locales import Catalog, Locale
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import web_ui
from tests.conftest import REPO_ROOT
from tests.guide_world import QAITBAY, SPHINX, made_guide
from tests.portal_world import build_portal_world

NODE = shutil.which("node")
HARNESS = REPO_ROOT / "tests" / "js" / "page_harness.js"
MARKUP = '<img src=x onerror="alert(1)">'
KEY = re.compile(r"[A-Za-z0-9_-]{22}")
needs_node = pytest.mark.skipif(
    NODE is None, reason="Node.js is not installed: the page script cannot be executed"
)
pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def catalogs() -> dict[str, Catalog]:
    return {locale.value: catalog for locale, catalog in read_catalogs(web_ui.GUIDE_LOCALES_DIR).items()}


def _asset(name: str) -> str:
    return (web_ui.STATIC_DIR / name).read_text(encoding="utf-8")


def _ok(response: Any) -> dict[str, Any]:
    assert response.status_code < 300, response.text
    return {"status": response.status_code, "body": response.json() if response.content else None}


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> dict[str, Any]:
    pw = build_portal_world(tmp_path_factory.mktemp("page-guide"), registry)
    guide = made_guide(pw, pw.a, (SPHINX, QAITBAY))
    routes: dict[str, Any] = {
        f"GET /v1/guest/guides/{guide.code}": _ok(pw.client.get(f"/v1/guest/guides/{guide.code}")),
        "/v1/landmarks": _ok(pw.client.get("/v1/landmarks")),
        f"/v1/landmarks/{SPHINX}": _ok(pw.client.get(f"/v1/landmarks/{SPHINX}")),
        f"/v1/landmarks/{QAITBAY}": _ok(pw.client.get(f"/v1/landmarks/{QAITBAY}")),
        f"POST /v1/guest/guides/{guide.code}/events": {"status": 204, "body": None},
        "/static/locales/landmarks.json": {
            "status": 200,
            "body": json.loads((web_ui.LOCALES_DIR / "landmarks.json").read_text(encoding="utf-8")),
        },
    }
    for name in web_ui.GUIDE_LOCALE_FILES:
        routes[f"/static/locales/guide/{name}"] = {
            "status": 200,
            "body": json.loads((web_ui.GUIDE_LOCALES_DIR / name).read_text(encoding="utf-8")),
        }
    return {"pw": pw, "guide": guide, "routes": routes}


def _scenarios(world: dict[str, Any]) -> list[dict[str, Any]]:
    code = world["guide"].code
    routes = world["routes"]
    guide_key = f"GET /v1/guest/guides/{code}"

    def refused(status: int, error: str) -> dict[str, Any]:
        changed = copy.deepcopy(routes)
        changed[guide_key] = {"status": status, "body": {"code": error, "detail": "x", "errors": []}}
        return dict(changed)

    hostile = copy.deepcopy(routes)  # SYNTHETIC: hostile text in every field the page writes
    hostile[guide_key]["body"].update(
        partner_name=f"Partner {MARKUP}",
        label=f"Label {MARKUP}",
        title=f"Title {MARKUP}",
        note=f"Note {MARKUP}\nsecond line",
        stops=[SPHINX, "lm_<b>", "javascript:alert(1)", SPHINX, QAITBAY],
    )
    hostile[f"/v1/landmarks/{SPHINX}"]["body"]["sources"].append(
        {"title": f"Source {MARKUP}", "url": "javascript:alert(3)", "publisher": MARKUP, "license": MARKUP}
    )
    unreachable_events = copy.deepcopy(routes)
    unreachable_events[f"POST /v1/guest/guides/{code}/events"] = {"unreachable": True}
    return [
        {
            "name": "allowed-then-stopped",
            "routes": routes,
            "search": f"?x={code}",
            "steps": [
                ["snapshot", "opened"],
                ["click", f"show-{SPHINX}"],  # before any choice: nothing is counted
                ["snapshot", "viewed-before"],
                ["click", "counting-yes"],
                ["snapshot", "allowed"],
                ["click", "counting-yes"],  # hidden once allowed: nothing happens
                ["click", f"show-{QAITBAY}"],
                ["snapshot", "viewed"],
                ["click", "counting-no"],
                ["snapshot", "stopped"],
            ],
        },
        {
            "name": "declined",
            "routes": routes,
            "search": f"?x={code}",
            "steps": [["click", "counting-no"], ["click", f"show-{SPHINX}"], ["click", f"show-{QAITBAY}"]],
        },
        {
            # allowed, stopped and allowed again: the opening is counted once per opening of the page
            "name": "allowed-stopped-allowed",
            "routes": routes,
            "search": f"?x={code}",
            "steps": [
                ["click", "counting-yes"],
                ["click", "counting-no"],
                ["click", "counting-yes"],
                ["click", f"show-{SPHINX}"],
                ["click", f"show-{QAITBAY}"],
            ],
        },
        {
            # SYNTHETIC: a place's sources cannot be loaded, in Arabic: the retry button's name (post-fix)
            "name": "arabic-retry",
            "routes": {**routes, f"/v1/landmarks/{SPHINX}": {"unreachable": True}},
            "search": f"?x={code}&lang=ar",
            "steps": [["click", f"show-{SPHINX}"]],
        },
        {
            # SYNTHETIC: none of the guide page's catalogs loads; the question is not asked (page review 1)
            "name": "no-catalog",
            "routes": {
                key: value for key, value in routes.items() if not key.startswith("/static/locales/guide/")
            },
            "search": f"?x={code}",
            "steps": [["click", "counting-yes"], ["click", f"show-{SPHINX}"]],
        },
        {
            "name": "declined-then-allowed",
            "routes": routes,
            "search": f"?x={code}",
            "steps": [["click", "counting-no"], ["click", f"show-{SPHINX}"], ["click", "counting-yes"]],
        },
        {
            "name": "never-chosen",
            "routes": routes,
            "search": f"?x={code}",
            "steps": [["click", f"show-{SPHINX}"]],
        },
        {
            "name": "unavailable",
            "routes": refused(410, "guide_unavailable"),
            "search": f"?x={code}",
            "steps": [],
        },
        {"name": "unknown", "routes": refused(404, "not_found"), "search": f"?x={code}", "steps": []},
        {
            "name": "service-down",
            "routes": refused(503, "portal_unavailable"),
            "search": f"?x={code}",
            "steps": [],
        },
        {"name": "malformed-code", "routes": routes, "search": "?x=NOT-A-CODE%27", "steps": []},
        {"name": "no-code", "routes": routes, "search": "", "steps": []},
        {
            "name": "arabic",
            "routes": routes,
            "search": f"?x={code}&lang=ar",
            "steps": [["click", "counting-yes"], ["click", f"show-{SPHINX}"]],
        },
        {"name": "french", "routes": routes, "search": f"?x={code}", "languages": ["fr-FR"], "steps": []},
        {"name": "spanish", "routes": routes, "search": f"?x={code}&lang=es", "steps": []},
        {
            "name": "language-change",
            "routes": routes,
            "search": f"?x={code}",
            "steps": [
                ["click", "counting-yes"],
                ["change", "guide-language", "fr"],
                ["change", "guide-language", "ar"],
            ],
        },
        {
            "name": "hostile",
            "routes": hostile,
            "search": f"?x={code}",
            "steps": [["click", f"show-{SPHINX}"]],
        },
        {
            "name": "events-unreachable",
            "routes": unreachable_events,
            "search": f"?x={code}",
            "steps": [["click", "counting-yes"], ["click", f"show-{SPHINX}"]],
        },
    ]


@pytest.fixture(scope="module")
def reports(world: dict[str, Any], tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    if NODE is None:
        pytest.skip("Node.js is not installed")
    spec = {
        "script": str(web_ui.STATIC_DIR / "guide.js"),
        "html": str(web_ui.STATIC_DIR / web_ui.GUIDE_FILE),
        "snapshot": "guide",
        "scenarios": _scenarios(world),
    }
    path = tmp_path_factory.mktemp("guide-spec") / "spec.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    done = subprocess.run(
        [NODE, str(HARNESS), str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=True,
    )
    found = {report["name"]: report for report in json.loads(done.stdout)}
    for name, report in found.items():
        assert report["error"] is None, (name, report["error"])
    return found


def _at(reports: dict[str, Any], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


def _events(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [request for request in state["requests"] if request["address"].endswith("/events")]


# ----- consent ---------------------------------------------------------------------------------------------


@needs_node
def test_nothing_is_counted_before_the_guest_agrees(reports: dict[str, Any], world: dict[str, Any]) -> None:
    opened = _at(reports, "allowed-then-stopped", "opened")
    assert opened["visible"]["guide-body"] and opened["visible"]["counting"]
    assert opened["guide_title"] == "Synthetic guide route" and opened["active"] == "guide-title"
    assert _events(opened) == []
    # opening a place before choosing counts nothing either
    assert _events(_at(reports, "allowed-then-stopped", "viewed-before")) == []
    for name in (
        "declined",
        "never-chosen",
        "unavailable",
        "unknown",
        "service-down",
        "malformed-code",
        "no-code",
    ):
        assert _events(_at(reports, name)) == [], name
    # nothing a guest does is sent anywhere but this origin's guide route, and no request carries a credential
    for report in reports.values():
        for request in _at(reports, report["name"])["requests"]:
            assert request["address"].startswith(("/v1/", "/static/")), request
            assert request["authorization"] is None and request["credentials"] in {"omit", None}


@needs_node
def test_agreeing_counts_the_opening_and_each_place_once_and_stopping_counts_nothing_more(
    reports: dict[str, Any], world: dict[str, Any]
) -> None:
    code = world["guide"].code
    allowed = _events(_at(reports, "allowed-then-stopped", "allowed"))
    assert [(r["method"], r["address"], r["json"]["event"], r["json"]["landmark_id"]) for r in allowed] == [
        ("POST", f"/v1/guest/guides/{code}/events", "opened", None)
    ]
    sent = allowed[0]
    assert set(sent["json"]) == {
        "event",
        "landmark_id",
        "key",
        "consent",
    }  # the event alone, nothing about anyone
    assert sent["json"]["consent"] == "granted" and KEY.fullmatch(sent["json"]["key"])
    assert sent["credentials"] == "omit" and sent["authorization"] is None
    viewed = _events(_at(reports, "allowed-then-stopped", "viewed"))
    # the Sphinx was opened before the guest agreed: only the Qaitbay citadel, opened after, is counted
    assert [(r["json"]["event"], r["json"]["landmark_id"]) for r in viewed] == [
        ("opened", None),
        ("landmark_viewed", QAITBAY),
    ]
    assert len({r["json"]["key"] for r in viewed}) == 2  # a key of its own for each event
    stopped = _at(reports, "allowed-then-stopped", "stopped")
    assert _events(stopped) == viewed  # stopping sends nothing, and nothing after it
    assert stopped["counting_status"] == "Nothing is counted. The guide works the same."
    assert stopped["visible"]["counting-yes"] and not stopped["visible"]["counting-no"]
    assert stopped["yes"] == "Allow counting again"
    later = _at(reports, "declined-then-allowed")
    assert [(r["json"]["event"], r["json"]["landmark_id"]) for r in _events(later)] == [("opened", None)]


@needs_node
def test_the_page_says_what_counting_keeps_before_asking(reports: dict[str, Any]) -> None:
    opened = _at(reports, "allowed-then-stopped", "opened")
    assert opened["counting_ask"].startswith("Synthetic Tours A (fictional) would like to count")
    assert opened["counting_kept"] == (
        "After 90 days a total is no longer shown, and it is deleted within an hour while the service runs, "
        "or when it next starts."  # T6 final review F3: deleted every hour while the service runs
    )
    assert opened["counting_shown"] == (
        "Reports never show the organisation a total below 10; someone who also sends events to this guide "
        "could still work out a smaller one."
    )
    translated = opened["translated"]
    assert "No cookie is set and nothing is stored on your device." in translated["counting.never"]
    assert "no lawyer has reviewed it" in translated["counting.review"]
    assert opened["yes"] == "Allow counting" and opened["no"] == "Do not count"


@needs_node
def test_a_failed_count_changes_nothing_for_the_guest(reports: dict[str, Any]) -> None:
    state = _at(reports, "events-unreachable")
    assert state["visible"]["guide-body"] and state["problem"] is None
    assert len(_events(state)) == 2  # sent once each, never retried
    assert "Cited sources" in state["stops"][0]["text"]


# ----- what a guest sees ------------------------------------------------------------------------------------


@needs_node
def test_the_guide_shows_the_organisations_words_labelled_and_its_places_by_name(
    reports: dict[str, Any],
) -> None:
    state = _at(reports, "allowed-then-stopped", "viewed")
    assert state["partner"] == "A guide from Synthetic Tours A (fictional)"
    assert state["label"] == "Link: Synthetic guide" and state["note"] == "Synthetic business note"
    assert "It is not a cited source" in state["translated"]["guide.business"]
    assert "no distance, direction, opening hours or price" in state["translated"]["guide.not_route"]
    assert [stop["id"] for stop in state["stops"]] == [f"stop-{SPHINX}", f"stop-{QAITBAY}"]
    assert state["stops"][0]["names"] == [["Great Sphinx of Giza", "en", "ltr"]]
    assert state["stops"][0]["text"].startswith("Place 1 Great Sphinx of Giza")
    assert "Cited sources" in state["stops"][1]["text"]
    assert state["home"] == "/?lang=en"
    assert state["isolated"] >= 4  # the organisation's words, in their own direction
    assert state["forbidden"] == []


@needs_node
def test_unavailable_unknown_and_failing_guides_are_said_so(reports: dict[str, Any]) -> None:
    expected = {
        "unavailable": (
            "This guide is not available at the moment. "
            "The organisation may have withdrawn it or be updating it."
        ),
        "unknown": "This guide address is not valid. Check the address or scan the code again.",
        "malformed-code": "This guide address is not valid. Check the address or scan the code again.",
        "no-code": "This guide address is not valid. Check the address or scan the code again.",
        "service-down": "This guide cannot be opened on this server right now. Try again later.",
    }
    for name, text in expected.items():
        state = _at(reports, name)
        assert state["problem"] == text, name
        assert not state["visible"]["guide-body"] and not state["visible"]["counting"], name
        assert not state["guide_title"] and not state["partner"] and state["stops"] == [], name
    # a malformed code is never sent anywhere
    for name in ("malformed-code", "no-code"):
        assert not any("/v1/guest" in r["address"] for r in _at(reports, name)["requests"]), name
    # an unavailable guide asks nothing more of the service
    assert [
        r["address"] for r in _at(reports, "unavailable")["requests"] if r["address"].startswith("/v1/")
    ] == [f"/v1/guest/guides/{_code(reports)}"]


def _code(reports: dict[str, Any]) -> str:
    opened = _at(reports, "allowed-then-stopped", "opened")
    return str(
        next(r["address"] for r in opened["requests"] if "/v1/guest/" in r["address"]).rsplit("/", 1)[1]
    )


@needs_node
def test_hostile_text_stays_text_and_unsafe_addresses_are_not_links(reports: dict[str, Any]) -> None:
    state = _at(reports, "hostile")
    assert state["forbidden"] == []
    assert MARKUP in state["partner"] and MARKUP in state["guide_title"] and MARKUP in state["note"]
    assert MARKUP in state["label"]
    # malformed or repeated places are left out; the order of the rest is kept
    assert [stop["id"] for stop in state["stops"]] == [f"stop-{SPHINX}", f"stop-{QAITBAY}"]
    links = [href for stop in state["stops"] for href in stop["links"]]
    assert links and all(href.startswith(("https://", "http://")) for href in links)
    assert not any("javascript" in href for href in links)
    assert MARKUP in state["stops"][0]["text"]  # the hostile source's title, as text


@needs_node
def test_a_sources_link_on_its_own_line_is_a_touch_target(reports: dict[str, Any]) -> None:
    """T6 final review (Chromium at 375 px): "Read the source" stands on a line of its own and was 19 px
    tall; it takes the tourist page's rule for such links (``.inline-target``: 44 CSS pixels)."""
    state = _at(reports, "hostile")
    classes = [name for stop in state["stops"] for name in stop["link_classes"]]
    assert classes and all("inline-target" in name.split() for name in classes)
    css = re.sub(r"/\*.*?\*/", "", _asset("app.css"), flags=re.S)
    rule = re.search(r"\.inline-target\s*\{([^{}]*)\}", css)
    assert rule and re.search(r"min-height:\s*var\(--tap\)", rule.group(1))


@needs_node
def test_the_guide_in_arabic_french_and_spanish(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    arabic = _at(reports, "arabic")
    assert arabic["lang"] == "ar" and arabic["dir"] == "rtl"
    assert arabic["partner"].startswith(str(catalogs["ar"].messages["guide.partner"]).split("{")[0].strip())
    assert arabic["stops"][0]["names"][0][1:] == ["ar", "rtl"]
    assert "١" in arabic["stops"][0]["text"]  # Arabic-Indic digits
    assert arabic["counting_kept"].startswith("بعد ٩٠ يومًا لا يُعرض المجموع")
    assert [(r["json"]["event"], r["json"]["landmark_id"]) for r in _events(arabic)] == [
        ("opened", None),
        ("landmark_viewed", SPHINX),
    ]
    french = _at(reports, "french")
    assert french["lang"] == "fr" and french["visible"]["guide-draft"]
    assert french["partner"].startswith("Un guide proposé par")
    assert french["counting_kept"].startswith("Après 90 jours, un total n’est plus affiché")
    spanish = _at(reports, "spanish")
    assert spanish["lang"] == "es" and spanish["home"] == "/?lang=es"
    assert spanish["counting_shown"].startswith(
        "Los informes nunca muestran a la organización un total inferior a 10"
    )
    english = _at(reports, "allowed-then-stopped", "opened")
    assert not english["visible"]["guide-draft"]


@needs_node
def test_changing_the_language_keeps_the_guide_and_counts_nothing_again(
    reports: dict[str, Any], world: dict[str, Any]
) -> None:
    state = _at(reports, "language-change")
    code = world["guide"].code
    assert state["history"][-2:] == [f"?x={code}&lang=fr", f"?x={code}&lang=ar"]
    assert state["lang"] == "ar" and state["dir"] == "rtl"
    assert [r["json"]["event"] for r in _events(state)] == ["opened"]
    assert sum(1 for r in state["requests"] if r["address"] == f"/v1/guest/guides/{code}") == 1


# ----- the page's files -------------------------------------------------------------------------------------


def test_the_guide_page_uses_no_storage_markup_tracker_or_other_origin() -> None:
    script = _asset("guide.js")
    for forbidden in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
        "localStorage",
        "sessionStorage",
        "indexedDB",
        "document.cookie",
        "geolocation",
        "sendBeacon",
        "WebSocket",
        "serviceWorker",
        "navigator.userAgent",
        "screen.",
        "Authorization",
        "http://",
        "https://",
    ):
        assert forbidden not in script, forbidden
    page = _asset(web_ui.GUIDE_FILE)
    assert "<script>" not in page and "style=" not in page and "onclick" not in page.lower()
    assert re.findall(r'src="([^"]+)"', page) == ["/static/guide.js"]
    assert re.findall(r'href="(/static/[^"]+)"', page) == ["/static/app.css", "/static/guide.css"]
    assert '<meta name="robots" content="noindex, nofollow">' in page
    assert '<meta name="referrer" content="no-referrer">' in page


def test_the_guide_page_states_the_research_notice_word_for_word() -> None:
    notice = re.search(
        r'<span id="research-notice-text" lang="en" dir="ltr">([^<]+)</span>', _asset("index.html")
    )
    assert notice is not None
    assert f'<span id="guide-research-text" lang="en" dir="ltr">{notice.group(1)}</span>' in _asset(
        "guide.html"
    )


def test_every_key_the_guide_uses_exists_and_every_key_is_used(catalogs: dict[str, Catalog]) -> None:
    script = _asset("guide.js")
    page = _asset(web_ui.GUIDE_FILE)
    used = set(re.findall(r'\b(?:t|parts)\(\s*"([a-z_]+\.[a-z0-9_.]+)"', script))
    used |= set(re.findall(r'"([a-z]+\.[a-z0-9_]+)"', script)) & set(catalogs["en"].messages)
    used |= set(re.findall(r'data-i18n="([^"]+)"', page))
    source = catalogs["en"].messages
    assert used <= set(source), sorted(used - set(source))
    assert sorted(key for key in source if key not in used) == []
    for key, text in re.findall(r'data-i18n="([^"]+)"[^>]*>([^<]*)<', page):
        assert source[key] == text, key


def test_the_guide_catalogs_follow_the_catalog_rules(catalogs: dict[str, Catalog]) -> None:
    from eye_of_ra.domain.locales import check_catalogs  # noqa: PLC0415

    assert check_catalogs({Locale(code): catalog for code, catalog in catalogs.items()}) == []
    assert {code: catalog.review for code, catalog in catalogs.items()} == {
        "en": "source",
        "fr": "draft",
        "es": "draft",
        "ar": "draft",
    }
    texts = [
        str(text)
        for value in catalogs["fr"].messages.values()
        for text in (value.values() if isinstance(value, dict) else [value])
    ]
    french = " ".join(texts)
    assert chr(0xA0) + ":" in french and " :" not in french and " ;" not in french and "'" not in french


def test_the_tourist_page_loads_nothing_of_the_guide() -> None:
    page, script = _asset(web_ui.INDEX_FILE), _asset("app.js")
    assert "guide.js" not in page and "/v1/guest" not in script and "locales/guide" not in script


def test_the_guide_page_stays_small(world: dict[str, Any]) -> None:
    """Uncompressed bytes the guide page loads before its guide arrives (the HTML, the two stylesheets, the
    script and the English catalog). A provisional engineering budget of 64 KiB for T6, not an approved
    product budget; the tourist page's own T4 budget (176 KiB) is checked by test_page_mobile.py."""
    names = ("guide.html", "app.css", "guide.css", "guide.js")
    sizes = {name: len((web_ui.STATIC_DIR / name).read_bytes()) for name in names}
    sizes["locales/guide/en.json"] = len((web_ui.GUIDE_LOCALES_DIR / "en.json").read_bytes())
    assert sum(sizes.values()) < 64 * 1024, sizes


def test_the_guide_page_is_served_with_the_services_headers_and_never_framed(world: dict[str, Any]) -> None:
    client = world["pw"].client
    response = client.get("/guide?x=" + world["guide"].code)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    csp = response.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "connect-src 'self'" in csp and "script-src 'self'" in csp
    assert response.headers["x-frame-options"] == "DENY"  # no embeddable view in T6 (BLOCKED)
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "set-cookie" not in response.headers
    for name in web_ui.GUIDE_LOCALE_FILES:
        assert client.get(f"/static/locales/guide/{name}").status_code == 200
    for name in ("..%2Fen.json", "..%5Cen.json", "de.json", "en.json%00"):  # only the four files, by name
        assert client.get(f"/static/locales/guide/{name}").status_code == 404, name
    assert client.get("/static/guide.js").headers["content-type"].startswith("text/javascript")


def _unused(_path: Path) -> None:  # pragma: no cover - keeps Path for type checkers
    return None


@needs_node
def test_allowing_again_counts_the_opening_once(reports: dict[str, Any]) -> None:
    events = [
        (r["json"]["event"], r["json"]["landmark_id"])
        for r in _events(_at(reports, "allowed-stopped-allowed"))
    ]
    assert events == [("opened", None), ("landmark_viewed", SPHINX), ("landmark_viewed", QAITBAY)]


@needs_node
def test_without_its_texts_the_page_asks_nothing_and_counts_nothing(reports: dict[str, Any]) -> None:
    """T6 page review 1: if the page cannot word the notice, counting is neither offered nor agreed to."""
    state = _at(reports, "no-catalog")
    assert not state["visible"]["counting"] and _events(state) == []


@needs_node
def test_each_control_name_starts_with_its_visible_words(reports: dict[str, Any]) -> None:
    """WCAG 2.5.3 (T6 page review 4): the sources and retry buttons are named by their visible words first,
    in every language."""
    checked = 0
    for name in ("allowed-then-stopped", "arabic", "arabic-retry", "french", "spanish", "events-unreachable"):
        for stop in _at(reports, name)["stops"]:
            for button in stop["buttons"]:
                assert button["label"].startswith(button["text"]), (name, button)
                checked += 1
    assert checked >= 6


@needs_node
def test_the_choice_is_announced_once(reports: dict[str, Any]) -> None:
    """T6 page review 7: the status of the choice is written when the guest chooses, not at every redraw."""
    state = _at(reports, "allowed-stopped-allowed")
    assert state["live_writes"].get("counting-status") == 3  # allow, stop, allow


@needs_node
def test_the_retry_button_is_named_by_its_visible_words_in_arabic(reports: dict[str, Any]) -> None:
    (button,) = [
        b
        for stop in _at(reports, "arabic-retry")["stops"]
        for b in stop["buttons"]
        if b["id"] == f"show-{SPHINX}"
    ]
    assert button["text"] == "حاول مرة أخرى" and button["label"].startswith("حاول مرة أخرى: ")


def test_the_two_consent_choices_look_the_same() -> None:
    """T6 page review 6: neither choice is more prominent than the other."""
    page = _asset(web_ui.GUIDE_FILE)
    yes = re.search(r'<button class="([^"]+)" id="counting-yes"', page)
    no = re.search(r'<button class="([^"]+)" id="counting-no"', page)
    assert yes is not None and no is not None and yes.group(1) == no.group(1)
