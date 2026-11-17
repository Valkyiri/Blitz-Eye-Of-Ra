"""Discovery and itinerary on the page (tourism product T4): ``static/app.js`` runs unmodified under Node.js
(``tests/js/page_harness.js``) against answers of the SYNTHETIC service of ``tests/api_world.py``, given the
structured statements and the source catalogue of the committed corpus (``data/corpus/slice-0.2.0``), so the
coordinates shown are the ones the corpus quotes from Wikidata. Every other edit of a response (a missing or
malformed location, an extra landmark sharing a name, hostile text, a long list) is SYNTHETIC and says so.

This is the T4 development evaluation: each fixture below is one case of the brief's list (valid discovery,
missing coordinates, ambiguous matches, region filtering, duplicate stops, reordering, invalid ids, language
switching, missing visiting information, unknown landmarks, malicious metadata, the no-map fallback and
offline use). It measures the page's behaviour, not geographic accuracy: there is no route to be accurate
about, and the one-source coordinates are not cross-checked. Skipped without Node.js."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from eye_of_ra.adapters.corpus import read_corpus, read_corpus_metadata
from eye_of_ra.adapters.locale_files import read_catalogs
from eye_of_ra.domain.locales import Catalog
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import web_ui
from eye_of_ra.interfaces.composition import catalogue_sources, structured_chunks
from tests import fakes
from tests.api_world import build_world, image_part
from tests.conftest import REPO_ROOT

NODE = shutil.which("node")
HARNESS = REPO_ROOT / "tests" / "js" / "page_harness.js"
CORPUS = REPO_ROOT / "data" / "corpus" / "slice-0.2.0"
SPHINX, HATSHEPSUT, ABU_SIMBEL, QAITBAY = (
    "lm_great_sphinx",
    "lm_hatshepsut_temple",
    "lm_abu_simbel_great_temple",
    "lm_qaitbay_citadel",
)
NEFERTARI = "lm_abu_simbel_nefertari_temple"
# north to south by the latitude the corpus records: Alexandria, Giza, Luxor (West Bank), Nubia
NORTH_TO_SOUTH = [QAITBAY, SPHINX, HATSHEPSUT, ABU_SIMBEL]
LOCALES = ("en", "fr", "es", "ar")
MAX_STOPS = 20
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


def _detail_path(landmark_id: str) -> str:
    return f"/v1/landmarks/{landmark_id}"


def _clone(entry: dict[str, Any], landmark_id: str, name: str) -> dict[str, Any]:
    clone = copy.deepcopy(entry)
    clone.update(id=landmark_id, name_en=name, name_ar=name, aliases_en=[], location=None)
    return clone


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> dict[str, Any]:
    chunks = tuple(read_corpus(CORPUS))
    world = build_world(
        tmp_path_factory.mktemp("page-discovery"),
        registry,
        fact_chunks=structured_chunks(chunks),
        sources=catalogue_sources(read_corpus_metadata(CORPUS)),
    )
    landmarks = world.client.get("/v1/landmarks").json()
    details = {
        entry["id"]: {"status": 200, "body": world.client.get(_detail_path(entry["id"])).json()}
        for entry in landmarks["landmarks"]
    }
    unknown = world.client.post("/v1/identify", files=image_part(fakes.distractor_jpeg(3)))
    assert unknown.status_code == 200
    base = {
        "/v1/limits": {"status": 200, "body": world.client.get("/v1/limits").json()},
        "/v1/version": {"status": 200, "body": world.client.get("/v1/version").json()},
        "/v1/landmarks": {"status": 200, "body": landmarks},
        **{_detail_path(landmark_id): detail for landmark_id, detail in details.items()},
    }
    by_id = {entry["id"]: entry for entry in landmarks["landmarks"]}

    def listing(entries: list[dict[str, Any]]) -> dict[str, Any]:
        return {"status": 200, "body": {**landmarks, "count": len(entries), "landmarks": entries}}

    # SYNTHETIC: Hatshepsut without a location; Qaitbay and Abu Simbel with locations the page must not use
    missing = copy.deepcopy(landmarks["landmarks"])
    for entry in missing:
        if entry["id"] == HATSHEPSUT:
            entry["location"] = None
        elif entry["id"] == QAITBAY:
            entry["location"] = {**entry["location"], "latitude": "31.2"}
        elif entry["id"] == ABU_SIMBEL:
            entry["location"] = {**entry["location"], "scope": "city"}
    malformed = [
        {**by_id[SPHINX], "location": location}
        for location in (
            {**by_id[SPHINX]["location"], "latitude": 1e9},
            {**by_id[SPHINX]["location"], "latitude": -29.97527},
            {**by_id[SPHINX]["location"], "longitude": None},
            [29.9, 31.1],
            "29.9, 31.1",
            # review S4: a position without its source, and one whose source has no web address
            {"latitude": 29.9, "longitude": 31.1, "scope": "landmark"},
            {**by_id[SPHINX]["location"], "source_url": "javascript:alert(1)"},
            # final review, F3 and F4: a longitude out of range or west, and a day that is not a real day
            {**by_id[SPHINX]["location"], "longitude": 181.0},
            {**by_id[SPHINX]["location"], "longitude": -31.0},
            {**by_id[SPHINX]["location"], "retrieved_at": "2026-13-45T00:00:00Z"},
            {**by_id[SPHINX]["location"], "validation": "cross_checked"},
            # post-fix review, finding 3: each condition on its own
            {**by_id[SPHINX]["location"], "source_publisher": ""},
            {**by_id[SPHINX]["location"], "item": "X1"},
            {**by_id[SPHINX]["location"], "retrieved_at": "yesterday"},
        )
    ]
    malformed = [{**entry, "id": f"lm_bad_location_{index}"} for index, entry in enumerate(malformed)]
    # SYNTHETIC: the small temple of Abu Simbel (a registry landmark this gallery does not serve) listed next
    # to the great one, so that "Abu Simbel" names two landmarks
    small = next(item for item in registry.landmarks if item.id == NEFERTARI)
    sharing = [
        *landmarks["landmarks"],
        {
            **_clone(by_id[ABU_SIMBEL], NEFERTARI, small.name_en),
            "name_ar": small.name_ar,
            "aliases_en": list(small.aliases_en),
        },
    ]
    # SYNTHETIC (review U7): two landmarks with the same name at two sites
    twins = [
        _clone(by_id[SPHINX], "lm_twin_a", "Twin temple"),
        {**_clone(by_id[ABU_SIMBEL], "lm_twin_b", "Twin temple")},
    ]
    # SYNTHETIC (review S2): fields of the wrong type in a catalogue entry
    odd_fields = [
        {
            **by_id[SPHINX],
            "kind": {"toString": 0},
            "name_ar": {"toString": None},
            "aliases_en": [1, None, "Sphinx"],
        },
        by_id[QAITBAY],
    ]
    # SYNTHETIC (review S6): more entries than the page lists
    crowd = [_clone(by_id[SPHINX], f"lm_crowd_{index:03d}", f"Crowd {index:03d}") for index in range(600)]
    # SYNTHETIC (review S1): sources that are not objects, or whose title is not text
    odd_detail = copy.deepcopy(details[SPHINX]["body"])
    odd_detail["sources"] = [
        None,
        5,
        "x",
        [],
        {"title": {"toString": None}},
        {"title": "", "url": "https://example.invalid/untitled"},
        {
            "title": "Bad date",
            "retrieved_at": "2026-02-30T00:00:00Z",
            "url": "https://example.invalid/bad-date",
        },
        odd_detail["sources"][0],
    ]
    # SYNTHETIC (final review, F2): a French catalog whose count text cannot be worded (no "other" form), so
    # drawing discovery fails; the rest of the page must still be drawn and its controls refreshed
    broken_fr = json.loads((web_ui.LOCALES_DIR / "fr.json").read_text(encoding="utf-8"))
    broken_fr["messages"]["discover.count"] = {"one": "{count} monument affiché."}
    broken_fr_route = {"/static/locales/fr.json": {"status": 200, "body": broken_fr}}
    # SYNTHETIC: a duplicated id and ids that are not landmark ids
    invalid = [
        by_id[SPHINX],
        copy.deepcopy(by_id[SPHINX]),
        _clone(by_id[QAITBAY], "LM_UPPER", "Upper-case id"),
        _clone(by_id[QAITBAY], "lm_<b>x</b>", "Markup id"),
        _clone(by_id[QAITBAY], "../v1/limits", "Path id"),
        _clone(by_id[QAITBAY], "lm_x?y=1", "Query id"),
        _clone(by_id[QAITBAY], "", "Empty id"),
        {"id": "lm_no_site", "name_en": "No site", "region": by_id[QAITBAY]["region"]},
        "lm_a_string",
        None,
    ]
    # SYNTHETIC: one more landmark than an itinerary holds
    many = [
        _clone(by_id[SPHINX], f"lm_synthetic_{index:02d}", f"Synthetic {index:02d}") for index in range(21)
    ]
    # SYNTHETIC: hostile text in every field the page writes, and addresses that are not http(s)
    markup = '<img src=x onerror="alert(1)">'
    hostile_entry = copy.deepcopy(by_id[SPHINX])
    hostile_entry.update(
        name_en=f"Sphinx {markup}",
        aliases_en=[f"<script>alert(2)</script>{markup}"],
        kind="<b>statue</b>",
    )
    hostile_entry["site"] = {**hostile_entry["site"], "name_en": f"Giza {markup}"}
    hostile_entry["region"] = {**hostile_entry["region"], "name_en": f"Region {markup}"}
    hostile_entry["location"] = {
        **hostile_entry["location"],
        "source_publisher": f"Publisher {markup}",
        "source_url": "javascript:alert(3)",
        "retrieved_at": f"{markup}",
    }
    hostile_detail = copy.deepcopy(details[SPHINX]["body"])
    hostile_detail["sources"] = [
        {**source, "title": f"Title {markup}", "publisher": f"<i>{markup}</i>", "url": url}
        for source, url in zip(
            hostile_detail["sources"][:3],
            ["javascript:alert(4)", "data:text/html,<script>alert(5)</script>", "https://example.invalid/ok"],
            strict=False,
        )
    ]
    # SYNTHETIC: a service that answers with another landmark's detail
    mismatch = {"status": 200, "body": details[QAITBAY]["body"]}

    def add(*ids: str) -> list[list[str]]:
        return [["click", f"add-{landmark_id}"] for landmark_id in ids]

    scenarios: list[dict[str, Any]] = [
        {"name": "opened", "routes": base, "steps": []},
        *(
            {"name": f"opened-{locale}", "search": f"?lang={locale}", "routes": base, "steps": []}
            for locale in LOCALES[1:]
        ),
        {"name": "missing", "routes": {**base, "/v1/landmarks": listing(missing)}, "steps": []},
        {"name": "malformed", "routes": {**base, "/v1/landmarks": listing(malformed)}, "steps": []},
        {
            "name": "search",
            "routes": base,
            "steps": [
                ["input", "discover-query", "temple"],
                ["snapshot", "temple"],
                ["input", "discover-query", "QAITBEY"],
                ["snapshot", "alias"],
                ["input", "discover-query", "Qaïtbay  citadel!"],
                ["snapshot", "folded"],
                ["input", "discover-query", "Luxor"],
                ["snapshot", "region"],
                ["input", "discover-query", "Karnak"],
                ["snapshot", "unsupported"],
                ["input", "discover-query", "Eiffel Tower"],
                ["snapshot", "unknown"],
                ["input", "discover-query", "x" * 200],
                ["snapshot", "long"],
                ["input", "discover-query", ""],
            ],
        },
        {
            "name": "search-ar",
            "search": "?lang=ar",
            "routes": base,
            "steps": [["input", "discover-query", "ابو الهول"], ["snapshot", "sphinx"]],
        },
        {
            "name": "search-fr",
            "search": "?lang=fr",
            "routes": base,
            "steps": [["input", "discover-query", "louxor"], ["snapshot", "louxor"]],
        },
        {
            "name": "ambiguous",
            "routes": {**base, "/v1/landmarks": listing(sharing)},
            "steps": [
                ["input", "discover-query", "Nubia"],
                ["snapshot", "region"],
                ["input", "discover-query", "Abu Simbel"],
            ],
        },
        {
            "name": "filters",
            "routes": base,
            "steps": [
                ["select", "discover-region", "reg_luxor_west"],
                ["snapshot", "luxor"],
                ["select", "discover-kind", "fortress"],
                ["snapshot", "none"],
                ["select", "discover-region", ""],
                ["snapshot", "fortress"],
                ["select", "discover-region", "reg_karnak_not_offered"],
            ],
        },
        {
            "name": "plan",
            "routes": base,
            "steps": [
                *add(SPHINX, HATSHEPSUT, QAITBAY),
                ["snapshot", "three"],
                ["click", f"stop-up-{QAITBAY}"],
                ["snapshot", "up-once"],
                ["click", f"stop-up-{QAITBAY}"],
                ["snapshot", "top"],
                ["click", f"stop-up-{QAITBAY}"],
                ["click", f"stop-down-{HATSHEPSUT}"],
                ["snapshot", "bottom-blocked"],
                ["click", f"stop-remove-{SPHINX}"],
                ["snapshot", "removed-middle"],
                ["click", f"stop-remove-{HATSHEPSUT}"],
                ["snapshot", "removed-last"],
                ["click", f"add-{QAITBAY}"],
                ["snapshot", "removed-from-card"],
                *add(ABU_SIMBEL, SPHINX),
                ["click", "itinerary-clear"],
                ["snapshot", "cleared"],
                ["click", "itinerary-undo"],
            ],
        },
        {
            "name": "plan-language",
            "routes": base,
            "steps": [
                *add(ABU_SIMBEL, SPHINX),
                ["input", "discover-query", "temple"],
                ["select", "discover-region", "reg_nubia"],
                ["language", "ar"],
                ["snapshot", "ar"],
                ["click", f"stop-up-{SPHINX}"],
                ["snapshot", "ar-moved"],
                ["language", "fr"],
                ["snapshot", "fr"],
                ["language", "es"],
            ],
        },
        {
            "name": "duplicates",
            "routes": {**base, "/v1/landmarks": listing(invalid)},
            "steps": [
                *add(SPHINX),
                ["snapshot", "added"],
                *add(SPHINX),
                ["snapshot", "toggled"],
                ["click", "add-LM_UPPER"],
                ["click", "show-sources-LM_UPPER"],
            ],
        },
        {
            "name": "full",
            "routes": {**base, "/v1/landmarks": listing(many)},
            "steps": add(*(e["id"] for e in many)),
        },
        {
            "name": "sources",
            "routes": {**base, _detail_path(SPHINX): {**details[SPHINX], "hold": "detail"}},
            "steps": [
                ["click", f"show-sources-{SPHINX}"],
                ["snapshot", "loading"],
                ["release", "detail"],
            ],
        },
        {
            "name": "offline",
            "routes": {**base, _detail_path(SPHINX): {"unreachable": True}},
            "steps": [
                ["offline"],
                ["click", f"show-sources-{SPHINX}"],
                ["snapshot", "failed"],
                *add(SPHINX, QAITBAY),
                ["click", f"stop-up-{QAITBAY}"],
                ["snapshot", "planned"],
                ["online"],
                ["route", _detail_path(SPHINX), details[SPHINX]],
                ["click", f"retry-sources-{SPHINX}"],
            ],
        },
        {
            "name": "mismatch",
            "routes": {**base, _detail_path(SPHINX): mismatch},
            "steps": [["click", f"show-sources-{SPHINX}"]],
        },
        {
            "name": "hostile",
            "search": "?lang=ar",
            "routes": {
                **base,
                "/v1/landmarks": listing([hostile_entry, by_id[QAITBAY]]),
                _detail_path(SPHINX): {"status": 200, "body": hostile_detail},
            },
            "steps": [
                ["input", "discover-query", f"{markup} zzz"],
                ["snapshot", "query"],
                ["input", "discover-query", ""],
                ["click", f"show-sources-{SPHINX}"],
                *add(SPHINX),
                ["language", "en"],
            ],
        },
        {
            "name": "no-catalogue",
            "routes": {**base, "/v1/landmarks": {"unreachable": True}},
            "steps": [],
        },
        {
            # review U1: the visitor moves on while the sources load
            "name": "focus-during-sources",
            "routes": {**base, _detail_path(SPHINX): {**details[SPHINX], "hold": "detail"}},
            "steps": [
                ["click", f"show-sources-{SPHINX}"],
                *add(QAITBAY),
                ["snapshot", "moved"],
                ["release", "detail"],
            ],
        },
        {
            # review U2: the count is spoken once typing pauses, and only when it changed
            "name": "spoken",
            "routes": base,
            "steps": [
                ["input", "discover-query", "t"],
                ["input", "discover-query", "te"],
                ["input", "discover-query", "temple"],
                ["snapshot", "typing"],
                ["elapse"],
                ["snapshot", "paused"],
                *add(HATSHEPSUT, ABU_SIMBEL),
                ["click", f"stop-up-{ABU_SIMBEL}"],
                ["snapshot", "planned"],
                ["input", "discover-query", "temple "],
                ["elapse"],
                ["snapshot", "same"],
                ["select", "discover-region", "reg_nubia"],
            ],
        },
        {
            "name": "twins",
            "routes": {**base, "/v1/landmarks": listing(twins)},
            "steps": [*add("lm_twin_a"), ["click", "show-sources-lm_twin_b"]],
        },
        {
            "name": "odd-fields",
            "search": "?lang=ar",
            "routes": {**base, "/v1/landmarks": listing(odd_fields)},
            "steps": [["input", "discover-query", "sphinx"], ["snapshot", "searched"], *add(SPHINX)],
        },
        {
            "name": "odd-sources",
            "routes": {**base, _detail_path(SPHINX): {"status": 200, "body": odd_detail}},
            "steps": [
                ["click", f"show-sources-{SPHINX}"],
                ["snapshot", "shown"],
                ["input", "discover-query", "giza"],
                *add(SPHINX),
                ["language", "fr"],
            ],
        },
        {
            # review S5: a request for sources that never ends is given up and can be asked again
            "name": "sources-timeout",
            "routes": {**base, _detail_path(SPHINX): {**details[SPHINX], "hold": "never"}},
            "steps": [
                ["click", f"show-sources-{SPHINX}"],
                ["elapse"],
                ["snapshot", "given-up"],
                ["route", _detail_path(SPHINX), details[SPHINX]],
                ["click", f"retry-sources-{SPHINX}"],
            ],
        },
        {"name": "crowd", "routes": {**base, "/v1/landmarks": listing(crowd)}, "steps": []},
        {
            # final review, F1: a focus inside the itinerary survives a change of language
            "name": "focus-language",
            "routes": base,
            "steps": [
                *add(SPHINX, QAITBAY),
                ["click", f"stop-down-{SPHINX}"],
                ["snapshot", "moved"],
                ["language", "fr"],
            ],
        },
        {
            # final review, F3: a focus on a location's link survives another landmark's sources
            "name": "focus-on-location-link",
            "routes": {**base, _detail_path(QAITBAY): {**details[QAITBAY], "hold": "detail"}},
            "steps": [
                ["click", f"show-sources-{QAITBAY}"],
                ["click", f"location-link-{SPHINX}"],
                ["release", "detail"],
            ],
        },
        {
            # final review, F2: drawing discovery fails after a change of language
            "name": "broken-switch",
            "routes": {**base, **broken_fr_route},
            "steps": [
                ["choose", {"name": "IMG_0006.jpg", "type": "image/jpeg", "size": 4096}],
                ["language", "fr"],
            ],
        },
        {
            # final review, F2 (and P8): drawing discovery fails at start-up
            "name": "broken-start",
            "search": "?lang=fr",
            "routes": {**base, **broken_fr_route},
            "steps": [["choose", {"name": "IMG_0007.jpg", "type": "image/jpeg", "size": 4096}]],
        },
        {
            # post-fix review, finding 5: the focus on a source's link survives another landmark's sources
            "name": "focus-on-link",
            "routes": {**base, _detail_path(QAITBAY): {**details[QAITBAY], "hold": "detail"}},
            "steps": [
                ["click", f"show-sources-{SPHINX}"],
                ["click", f"show-sources-{QAITBAY}"],
                ["click", f"source-link-{SPHINX}-0"],
                ["release", "detail"],
            ],
        },
        {
            "name": "unknown-photograph",
            "routes": {**base, "/v1/identify": {"status": 200, "body": unknown.json()}},
            "steps": [["choose", {"name": "IMG_0005.jpg", "type": "image/jpeg", "size": 4096}], ["identify"]],
        },
    ]
    spec_path = tmp_path_factory.mktemp("page-discovery-spec") / "spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "script": str(web_ui.STATIC_DIR / "app.js"),
                "html": str(web_ui.STATIC_DIR / web_ui.INDEX_FILE),
                "locales": str(web_ui.LOCALES_DIR),
                "scenarios": scenarios,
            }
        ),
        encoding="utf-8",
    )
    if NODE is None:
        return {}
    completed = subprocess.run(
        [NODE, str(HARNESS), str(spec_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    found: dict[str, Any] = {report["name"]: report for report in json.loads(completed.stdout)}
    for report in found.values():
        assert report["error"] is None, (report["name"], report["error"])
    found["_landmarks"] = by_id
    found["_details"] = {key: value["body"] for key, value in details.items()}
    found["_markup"] = markup
    return found


def _at(reports: dict[str, Any], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


def _places(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [place for group in state["discover"]["groups"] for place in group["places"]]


def _ids(state: dict[str, Any]) -> list[str]:
    return [place["id"].removeprefix("place-") for place in _places(state)]


def _place(state: dict[str, Any], landmark_id: str) -> dict[str, Any]:
    return next(place for place in _places(state) if place["id"] == f"place-{landmark_id}")


def _stops(state: dict[str, Any]) -> list[str]:
    return [stop["id"].removeprefix("stop-") for stop in state["itinerary"]["stops"]]


def _squash(text: str | None) -> str:
    """Text without white space (the harness sets an element such as a ``<bdi>`` off by spaces)."""
    return "".join((text or "").split())


def _detail_requests(state: dict[str, Any]) -> list[str]:
    return [sent["address"] for sent in state["requests"] if sent["address"].startswith("/v1/landmarks/")]


# ----- valid discovery and the no-map fallback -------------------------------------------------------------


@needs_node
def test_every_supported_landmark_is_listed_by_region_from_north_to_south(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "opened")
    found = reports["_landmarks"]
    assert _ids(state) == NORTH_TO_SOUTH
    assert [group["region"] for group in state["discover"]["groups"]] == [
        found[landmark_id]["region"]["name_en"] for landmark_id in NORTH_TO_SOUTH
    ]
    assert state["discover"]["count"] == "4 landmarks shown." and state["discover"]["empty"] is None
    # the filters offer exactly the regions and kinds of the supported landmarks
    assert state["discover"]["regions"][0] == ["", "All regions"]
    assert sorted(value for value, _label in state["discover"]["regions"][1:]) == sorted(
        found[landmark_id]["region"]["id"] for landmark_id in NORTH_TO_SOUTH
    )
    assert [label for _value, label in state["discover"]["kinds"]] == [
        "All kinds",
        "Statue",
        "Mortuary temple",
        "Rock-cut temple",
        "Fortress",
    ]
    # nothing is asked of the service beyond what the page asked before T4
    assert _detail_requests(state) == []
    assert state["itinerary"] == {"empty": True, "clear": False, "undo": False, "status": "", "stops": []}
    assert state["forbidden"] == []
    assert _text(catalogs, "en", "discover.map_note") == state["discover"]["map_note"]


@needs_node
def test_a_location_is_approximate_with_its_one_source_and_the_site_is_named_when_it_is_the_sites(
    reports: dict[str, Any],
) -> None:
    state = _at(reports, "opened")
    sphinx, abu_simbel = _place(state, SPHINX), _place(state, ABU_SIMBEL)
    # two decimal places (about a kilometre): the five the corpus records are not presented as precision
    assert sphinx["location"] == "Approximate location: 29.98° N, 31.14° E"
    assert abu_simbel["location"] == "Approximate location of its site, Abu Simbel: 22.34° N, 31.63° E"
    for place in (sphinx, abu_simbel):
        assert (
            "Recorded by one source, Wikidata (retrieved 2026-11-09), and not checked against a second."
            in (place["text"])
        )
        assert not place["missing"]
        assert len(place["links"]) == 1 and place["links"][0].startswith(
            "https://www.wikidata.org/w/index.php?"
        )
    assert "29.97527" not in sphinx["text"] and "31.13768" not in sphinx["text"]


@needs_node
def test_no_map_tile_image_or_other_origin_is_used(reports: dict[str, Any]) -> None:
    for name in ("opened", "plan", "sources", "opened-ar"):
        state = _at(reports, name)
        assert state["discover"]["images"] == 0 and state["discover"]["styles"] == 0
        assert all(
            sent["address"].startswith("/") and not sent["address"].startswith("//")
            for sent in state["requests"]
        ), state["requests"]
        for link in state["discover"]["links"]:
            assert link["href"].startswith("https://") and link["rel"] == "noopener noreferrer"
    script = (web_ui.STATIC_DIR / "app.js").read_text(encoding="utf-8").lower()
    page = (web_ui.STATIC_DIR / web_ui.INDEX_FILE).read_text(encoding="utf-8").lower()
    for word in ("leaflet", "openstreetmap", "mapbox", "maps.google", "tile.", "<canvas", "<iframe"):
        assert word not in script and word not in page, word
    # the two new sections draw no picture; the page's drawings are still the three icons of T3 (the brand
    # mark, the camera and the drop zone), all above them
    sections = page[
        page.index('<section class="panel panel-wide" id="discover"') : page.index('id="disclosure"')
    ]
    assert not re.search(r"<(svg|img|canvas|iframe|picture|object|embed)\b", sections)
    assert page.count("<svg") == 3 and page.rindex("<svg") < page.index('id="discover"')


# ----- missing and malformed coordinates -------------------------------------------------------------------


@needs_node
def test_a_landmark_without_a_usable_location_says_so_and_is_listed_last(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "missing")
    not_available = _text(catalogs, "en", "discover.location_none")
    for landmark_id in (HATSHEPSUT, QAITBAY, ABU_SIMBEL):
        place = _place(state, landmark_id)
        assert place["missing"] and place["location"] == not_available
        assert place["links"] == []
    assert _place(state, SPHINX)["location"] == "Approximate location: 29.98° N, 31.14° E"
    # regions without any location follow those with one, in the catalogue's order
    assert _ids(state)[0] == SPHINX
    bad = _at(reports, "malformed")
    assert len(_places(bad)) == 14 and all(place["missing"] for place in _places(bad))
    assert all(place["location"] == not_available and place["links"] == [] for place in _places(bad))


# ----- search, ambiguity and unknown landmarks -------------------------------------------------------------


@needs_node
def test_a_name_shared_by_two_landmarks_lists_both_and_asks_which_is_meant(reports: dict[str, Any]) -> None:
    temple = _at(reports, "search", "temple")
    assert _ids(temple) == [HATSHEPSUT, ABU_SIMBEL]
    # the ambiguity says the count itself (review U2: no sentence twice)
    assert _squash(temple["discover"]["count"]) == _squash(
        "2 landmarks match “temple”: choose the one you mean."
    )
    assert temple["discover"]["isolated"] == ["temple"]
    # a region both are in is not a name they share: both are listed, and nobody is asked to choose
    region = _at(reports, "ambiguous", "region")
    assert (
        set(_ids(region)) == {ABU_SIMBEL, NEFERTARI} and region["discover"]["count"] == "2 landmarks shown."
    )
    assert region["discover"]["isolated"] == []
    shared = _at(reports, "ambiguous")
    assert set(_ids(shared)) == {ABU_SIMBEL, NEFERTARI}
    assert _squash("2 landmarks match “Abu Simbel”: choose the one you mean.") in _squash(
        shared["discover"]["count"]
    )
    # neither is chosen for the visitor: both keep their own "Add" button and nothing is added
    assert all(place["button"]["text"] == "Add to my itinerary" for place in _places(shared))
    assert shared["itinerary"]["stops"] == []


@needs_node
def test_search_matches_aliases_and_places_without_case_accents_or_punctuation(
    reports: dict[str, Any],
) -> None:
    assert _ids(_at(reports, "search", "alias")) == [QAITBAY]
    assert _ids(_at(reports, "search", "folded")) == [QAITBAY]
    assert _ids(_at(reports, "search", "region")) == [HATSHEPSUT]
    # Arabic without hamza or diacritics finds the Sphinx; a French draft name of a region finds its landmark
    assert _ids(_at(reports, "search-ar", "sphinx")) == [SPHINX]
    assert _ids(_at(reports, "search-fr", "louxor")) == [HATSHEPSUT]
    # an empty query lists everything again
    assert _ids(_at(reports, "search")) == NORTH_TO_SOUTH


@needs_node
def test_a_landmark_the_service_cannot_recognise_is_never_offered(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    for at, query in (("unsupported", "Karnak"), ("unknown", "Eiffel Tower")):
        state = _at(reports, "search", at)
        assert _ids(state) == []
        assert _squash(state["discover"]["empty"]) == _squash(
            _text(catalogs, "en", "discover.none", query=query)
        )
        assert state["discover"]["count"] == "0 landmarks shown."
    # an unknown photograph adds nothing to the list or the itinerary, and names nothing
    state = _at(reports, "unknown-photograph")
    assert state["result"]["heading"] is None or "Sphinx" not in state["result"]["heading"]
    assert _ids(state) == NORTH_TO_SOUTH and state["itinerary"]["stops"] == []


@needs_node
def test_a_query_is_cut_to_80_characters_and_written_as_text(reports: dict[str, Any]) -> None:
    state = _at(reports, "search", "long")
    assert state["discover"]["isolated"] == ["x" * 80]
    hostile = _at(reports, "hostile", "query")
    assert f"{reports['_markup']} zzz" in hostile["discover"]["isolated"]
    assert hostile["forbidden"] == []


# ----- filters -----------------------------------------------------------------------------------------


@needs_node
def test_region_and_kind_filters_narrow_the_list_and_say_when_nothing_is_left(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    luxor = _at(reports, "filters", "luxor")
    assert _ids(luxor) == [HATSHEPSUT] and luxor["discover"]["region"] == "reg_luxor_west"
    none = _at(reports, "filters", "none")
    assert _ids(none) == [] and none["discover"]["empty"] == _text(catalogs, "en", "discover.none_filtered")
    assert _ids(_at(reports, "filters", "fortress")) == [QAITBAY]
    # a value the list does not offer selects nothing: every region again, still only fortresses
    end = _at(reports, "filters")
    assert end["discover"]["region"] == "" and _ids(end) == [QAITBAY]


# ----- the itinerary ---------------------------------------------------------------------------------------


@needs_node
def test_stops_are_added_in_the_order_chosen_and_say_what_is_not_verified(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "plan", "three")
    assert _stops(state) == [SPHINX, HATSHEPSUT, QAITBAY]
    stops = state["itinerary"]["stops"]
    assert [stop["number"] for stop in stops] == ["Stop 1", "Stop 2", "Stop 3"]
    visiting = _text(catalogs, "en", "itinerary.visiting")
    assert all(visiting in stop["text"] for stop in stops)
    assert "Approximate location, from one source: 29.98° N, 31.14° E" in stops[0]["text"]
    assert state["itinerary"]["status"] == "Added as stop 3: Citadel of Qaitbay."
    assert state["itinerary"]["clear"] and not state["itinerary"]["empty"]
    # the card says the landmark is in the itinerary, and the focus stays on its button
    assert _place(state, QAITBAY)["button"] == {
        "id": f"add-{QAITBAY}",
        "text": "Remove from my itinerary",
        "label": "Remove from my itinerary: Citadel of Qaitbay",
        "disabled": False,
    }
    assert state["active"] == f"add-{QAITBAY}"
    # no hours, prices, distances or travel times are given anywhere
    for stop in stops:
        assert not re.search(r"\b\d{1,2}:\d{2}\b|EGP|£|\$|\bkm\b|minutes?\b|hours? of", stop["text"])


@needs_node
def test_stops_are_reordered_with_buttons_that_keep_the_focus_and_announce_the_change(
    reports: dict[str, Any],
) -> None:
    once = _at(reports, "plan", "up-once")
    assert _stops(once) == [SPHINX, QAITBAY, HATSHEPSUT]
    assert (
        once["active"] == f"stop-up-{QAITBAY}"
        and once["itinerary"]["status"] == "Now stop 2: Citadel of Qaitbay."
    )
    top = _at(reports, "plan", "top")
    assert _stops(top) == [QAITBAY, SPHINX, HATSHEPSUT]
    # at the top its "Move up" is disabled, so the focus goes to its "Move down"
    assert top["active"] == f"stop-down-{QAITBAY}"
    first, last = top["itinerary"]["stops"][0], top["itinerary"]["stops"][-1]
    assert [button["disabled"] for button in first["buttons"]] == [True, False, False]
    assert [button["disabled"] for button in last["buttons"]] == [False, True, False]
    assert first["buttons"][0]["label"] == "Move up: Citadel of Qaitbay"
    blocked = _at(reports, "plan", "bottom-blocked")
    assert _stops(blocked) == _stops(top)
    assert blocked["blocked"] == [f"stop-up-{QAITBAY}", f"stop-down-{HATSHEPSUT}"]


@needs_node
def test_removing_a_stop_moves_the_focus_to_its_neighbour_and_clearing_empties_the_itinerary(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    middle = _at(reports, "plan", "removed-middle")
    assert _stops(middle) == [QAITBAY, HATSHEPSUT] and middle["active"] == f"stop-remove-{HATSHEPSUT}"
    assert middle["itinerary"]["status"] == "Removed from the itinerary: Great Sphinx of Giza."
    assert _place(middle, SPHINX)["button"]["text"] == "Add to my itinerary"
    last = _at(reports, "plan", "removed-last")
    assert _stops(last) == [QAITBAY] and last["active"] == f"stop-remove-{QAITBAY}"
    card = _at(reports, "plan", "removed-from-card")
    assert _stops(card) == [] and card["active"] == f"add-{QAITBAY}" and card["itinerary"]["empty"]
    # review U11: clearing can be undone; the focus goes to the button that does it
    cleared = _at(reports, "plan", "cleared")
    assert _stops(cleared) == [] and cleared["active"] == "itinerary-undo"
    assert cleared["itinerary"]["status"] == _text(catalogs, "en", "itinerary.cleared")
    assert (
        cleared["itinerary"]["undo"] and not cleared["itinerary"]["clear"] and cleared["itinerary"]["empty"]
    )
    end = _at(reports, "plan")
    assert _stops(end) == [ABU_SIMBEL, SPHINX] and end["active"] == "itinerary-title"
    assert end["itinerary"]["status"] == "2 stops are back in the itinerary."
    assert not end["itinerary"]["undo"] and end["itinerary"]["clear"]


@needs_node
def test_a_landmark_is_never_twice_in_the_itinerary_and_invalid_ids_are_never_listed(
    reports: dict[str, Any],
) -> None:
    added = _at(reports, "duplicates", "added")
    # one card for the duplicated id; ids that are not landmark ids, and entries without a site, are left out
    assert _ids(added) == [SPHINX] and _stops(added) == [SPHINX]
    toggled = _at(reports, "duplicates", "toggled")
    assert _stops(toggled) == [] and toggled["active"] == f"add-{SPHINX}"
    end = _at(reports, "duplicates")
    assert end["blocked"] == [None, None]  # no control exists for an id that is not a landmark id
    assert _detail_requests(end) == [] and end["forbidden"] == []


@needs_node
def test_the_itinerary_holds_at_most_20_stops(reports: dict[str, Any]) -> None:
    state = _at(reports, "full")
    assert len(_stops(state)) == MAX_STOPS
    left = [place for place in _places(state) if place["button"]["text"] == "Add to my itinerary"]
    # review U10: the last Add stays enabled and says why nothing was added; the reason is also on the page
    assert len(left) == 1 and not left[0]["button"]["disabled"] and state["blocked"] == []
    full = "The itinerary holds at most 20 stops: remove one to add another."
    assert state["itinerary"]["status"] == full and state["discover"]["full"] == full
    assert _at(reports, "opened")["discover"]["full"] is None


# ----- languages -------------------------------------------------------------------------------------------


@needs_node
def test_every_language_lists_the_same_landmarks_with_its_own_texts(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    for locale in LOCALES:
        state = _at(reports, "opened" if locale == "en" else f"opened-{locale}")
        assert _ids(state) == NORTH_TO_SOUTH, locale
        translated = state["language"]["translated"]
        for key in (
            "discover.title",
            "discover.map_note",
            "itinerary.title",
            "itinerary.note",
            "journey.explore",
        ):
            assert translated[key] == catalogs[locale].messages[key], (locale, key)
        assert state["discover"]["regions"][0][1] == catalogs[locale].messages["discover.region_all"]
        assert all(
            place["button"]["text"] == catalogs[locale].messages["discover.add"] for place in _places(state)
        )
    arabic = _at(reports, "opened-ar")
    assert arabic["language"]["dir"] == "rtl"
    assert _place(arabic, SPHINX)["name"] == "أبو الهول"
    # a name in another script inside Arabic text is isolated, and keeps its own direction
    assert ["en", "ltr"] in arabic["discover"]["directions"]
    assert "Wikidata" in arabic["discover"]["isolated"]


@needs_node
def test_switching_language_keeps_the_itinerary_query_and_filters(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    arabic = _at(reports, "plan-language", "ar")
    assert _stops(arabic) == [ABU_SIMBEL, SPHINX]
    assert arabic["discover"]["query"] == "temple" and arabic["discover"]["region"] == "reg_nubia"
    assert _ids(arabic) == [ABU_SIMBEL]
    assert arabic["language"]["dir"] == "rtl"
    assert [stop["name"] for stop in arabic["itinerary"]["stops"]][1] == "أبو الهول"
    visiting = _text(catalogs, "ar", "itinerary.visiting")
    assert all(visiting in stop["text"] for stop in arabic["itinerary"]["stops"])
    # an announcement belongs to the language it was made in
    assert arabic["itinerary"]["status"] == ""
    moved = _at(reports, "plan-language", "ar-moved")
    assert _stops(moved) == [SPHINX, ABU_SIMBEL] and moved["itinerary"]["status"].startswith(
        "أصبح الآن المحطة"
    )
    french = _at(reports, "plan-language", "fr")
    assert _stops(french) == [SPHINX, ABU_SIMBEL]
    assert [stop["number"] for stop in french["itinerary"]["stops"]] == ["Étape 1", "Étape 2"]
    spanish = _at(reports, "plan-language")
    assert spanish["discover"]["query"] == "temple" and _stops(spanish) == [SPHINX, ABU_SIMBEL]
    assert all(
        stop["buttons"][2]["text"] == catalogs["es"].messages["itinerary.remove"]
        for stop in spanish["itinerary"]["stops"]
    )


# ----- sources, offline and hostile responses --------------------------------------------------------------


@needs_node
def test_sources_are_fetched_only_when_asked_and_the_focus_waits_on_them(reports: dict[str, Any]) -> None:
    loading = _at(reports, "sources", "loading")
    assert _place(loading, SPHINX)["sources"] == "Loading its sources…"
    assert loading["discover"]["status"] == "Loading the sources about Great Sphinx of Giza…"
    assert loading["active"] == f"sources-{SPHINX}"
    end = _at(reports, "sources")
    assert _detail_requests(end) == [_detail_path(SPHINX)] and end["active"] == f"sources-{SPHINX}"
    sources = _place(end, SPHINX)["sources"]
    detail = reports["_details"][SPHINX]
    assert sources.startswith("Sources that can be quoted about it")
    assert all(source["title"] in sources for source in detail["sources"])
    assert "Retrieved 2026-11-09" in sources
    # source titles are English, marked as such
    assert set(_place(end, SPHINX)["links"]) >= {source["url"] for source in detail["sources"]}
    assert all(source["title"] in end["discover"]["english"] for source in detail["sources"])


@needs_node
def test_offline_the_list_and_the_itinerary_still_work_and_sources_can_be_tried_again(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    failed = _at(reports, "offline", "failed")
    assert failed["mobile"]["offline"]
    assert _text(catalogs, "en", "discover.sources_failed") in _place(failed, SPHINX)["sources"]
    assert failed["active"] == f"sources-{SPHINX}"
    planned = _at(reports, "offline", "planned")
    assert _stops(planned) == [QAITBAY, SPHINX]
    assert _detail_requests(planned) == [_detail_path(SPHINX)]  # planning asked nothing of the network
    end = _at(reports, "offline")
    assert not end["mobile"]["offline"]
    assert _detail_requests(end) == [_detail_path(SPHINX)] * 2
    assert _place(end, SPHINX)["sources"].startswith("Sources that can be quoted about it")


@needs_node
def test_a_detail_for_another_landmark_is_refused(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "mismatch")
    assert _text(catalogs, "en", "discover.sources_failed") in _place(state, SPHINX)["sources"]
    assert "Qaitbay" not in _place(state, SPHINX)["sources"]


@needs_node
def test_hostile_text_stays_text_and_unsafe_addresses_never_become_links(reports: dict[str, Any]) -> None:
    markup = reports["_markup"]
    for at in ("query", "end"):
        state = _at(reports, "hostile", at)
        assert state["forbidden"] == [] and state["discover"]["images"] == 0
        assert state["discover"]["styles"] == 0
        for link in state["discover"]["links"]:
            assert link["href"].startswith(("https://", "http://")), link
    end = _at(reports, "hostile")
    place = _place(end, SPHINX)
    assert markup in place["name"] and "<b>statue</b>" in place["text"]
    assert place["links"] == ["https://example.invalid/ok"]  # javascript: and data: are not linked
    # review S4: a location whose source has no web address or date is not shown at all
    assert place["missing"]
    assert _stops(end) == [SPHINX] and markup in end["itinerary"]["stops"][0]["name"]


@needs_node
def test_without_the_catalogue_nothing_is_listed_and_the_page_says_why(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "no-catalogue")
    assert state["discover"]["count"] == _text(catalogs, "en", "discover.unavailable")
    assert state["discover"]["groups"] == [] and state["itinerary"]["stops"] == []
    assert state["discover"]["regions"] == [["", "All regions"]]


# ----- review of T4: focus, announcements, names, malformed responses -------------------------------------


@needs_node
def test_review_u1_the_focus_stays_where_the_visitor_moved_it_while_sources_load(
    reports: dict[str, Any],
) -> None:
    moved = _at(reports, "focus-during-sources", "moved")
    assert moved["active"] == f"add-{QAITBAY}"
    end = _at(reports, "focus-during-sources")
    assert end["active"] == f"add-{QAITBAY}" and _stops(end) == [QAITBAY]
    assert end["discover"]["status"] == "The sources about Great Sphinx of Giza are shown."
    # where the focus was on the button pressed, it waits on the sources box (see the "sources" scenario)
    assert _at(reports, "sources")["active"] == f"sources-{SPHINX}"


@needs_node
def test_review_u2_the_count_is_spoken_once_typing_pauses_and_only_when_it_changes(
    reports: dict[str, Any],
) -> None:
    typing = _at(reports, "spoken", "typing")
    assert (
        typing["discover"]["status"] == ""
        and typing["discover"]["live_writes"].get("discover-status", 0) == 0
    )
    paused = _at(reports, "spoken", "paused")
    assert _squash(paused["discover"]["status"]) == _squash(
        "2 landmarks match “temple”: choose the one you mean."
    )
    assert paused["discover"]["live_writes"]["discover-status"] == 1
    # adding and moving stops redraws the list but says nothing about it
    planned = _at(reports, "spoken", "planned")
    assert planned["discover"]["live_writes"]["discover-status"] == 1
    # another query with the same result is not spoken again; a filter is spoken at once
    assert _at(reports, "spoken", "same")["discover"]["live_writes"]["discover-status"] == 1
    end = _at(reports, "spoken")
    assert end["discover"]["live_writes"]["discover-status"] == 2 and _ids(end) == [ABU_SIMBEL]


@needs_node
def test_review_u3_every_control_name_starts_with_its_visible_label_in_every_language(
    reports: dict[str, Any],
) -> None:
    checked = 0
    for name in ("opened", "opened-fr", "opened-es", "opened-ar", "plan-language", "offline"):
        for at in reports[name]["snapshots"]:
            state = _at(reports, name, at)
            buttons = [button for place in _places(state) for button in place["buttons"]]
            buttons += [button for stop in state["itinerary"]["stops"] for button in stop["buttons"]]
            for button in buttons:
                if button["label"] is not None:
                    assert button["label"].startswith(button["text"]), (name, at, button)
                    checked += 1
    assert checked > 50


@needs_node
def test_review_u7_landmarks_with_the_same_name_are_told_apart_by_their_site(reports: dict[str, Any]) -> None:
    state = _at(reports, "twins")
    labels = {place["id"]: place["button"]["label"] for place in _places(state)}
    sites = {
        landmark_id: reports["_landmarks"][source]["site"]["name_en"]
        for landmark_id, source in (("lm_twin_a", SPHINX), ("lm_twin_b", ABU_SIMBEL))
    }
    assert labels == {
        "place-lm_twin_a": f"Remove from my itinerary: Twin temple, {sites['lm_twin_a']}",
        "place-lm_twin_b": f"Add to my itinerary: Twin temple, {sites['lm_twin_b']}",
    }
    assert (
        state["itinerary"]["stops"][0]["buttons"][2]["label"] == f"Remove: Twin temple, {sites['lm_twin_a']}"
    )


@needs_node
def test_review_s2_a_field_of_the_wrong_type_leaves_the_service_ready(reports: dict[str, Any]) -> None:
    searched = _at(reports, "odd-fields", "searched")
    assert searched["service"]["state"] == "ready" and not searched["language"]["file_disabled"]
    assert _ids(searched) == [SPHINX]
    end = _at(reports, "odd-fields")
    assert _stops(end) == [SPHINX] and end["forbidden"] == []
    # the Arabic name was not text, so the English one is shown; the kind was not text, so none is named
    assert _place(end, SPHINX)["name"] == reports["_landmarks"][SPHINX]["name_en"]


@needs_node
def test_review_s1_sources_that_are_not_objects_are_left_out_and_the_page_keeps_working(
    reports: dict[str, Any],
) -> None:
    shown = _at(reports, "odd-sources", "shown")
    sources = _place(shown, SPHINX)["sources"]
    assert sources.count("Read the source on") == 2 and "toString" not in sources
    # final review, F4: a source dated 30 February is listed without a date, never as another day
    assert "Bad date" in sources and sources.count("Retrieved") == 1
    assert "https://example.invalid/untitled" not in _place(shown, SPHINX)["links"]  # a source needs a title
    end = _at(reports, "odd-sources")
    assert _ids(end) == [SPHINX] and _stops(end) == [SPHINX]
    assert end["language"]["lang"] == "fr" and end["discover"]["query"] == "giza"


@needs_node
def test_review_s5_sources_that_never_arrive_are_given_up_and_can_be_asked_again(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    given_up = _at(reports, "sources-timeout", "given-up")
    assert _text(catalogs, "en", "discover.sources_failed") in _place(given_up, SPHINX)["sources"]
    assert given_up["discover"]["status"] == "The sources about Great Sphinx of Giza could not be loaded."
    end = _at(reports, "sources-timeout")
    assert _place(end, SPHINX)["sources"].startswith("Sources that can be quoted about it")
    assert _detail_requests(end) == [_detail_path(SPHINX)] * 2


@needs_node
def test_review_s6_the_page_lists_at_most_500_landmarks(reports: dict[str, Any]) -> None:
    state = _at(reports, "crowd")
    assert len(_places(state)) == 500 and state["discover"]["count"] == "500 landmarks shown."
    # the cap is the list's: the coverage and the service's count stay the service's (post-fix finding 7)
    assert "600" in state["coverage"]["summary"] and len(state["coverage"]["items"]) == 600


@needs_node
def test_postfix_5_the_focus_on_a_sources_link_survives_another_landmarks_sources(
    reports: dict[str, Any],
) -> None:
    state = _at(reports, "focus-on-link")
    assert state["active"] == f"source-link-{SPHINX}-0"
    assert _place(state, QAITBAY)["sources"].startswith("Sources that can be quoted about it")


@needs_node
def test_postfix_6_the_filter_lists_are_filled_again_only_for_a_new_catalogue_or_language(
    reports: dict[str, Any],
) -> None:
    loaded = _at(reports, "opened")["discover"]["refills"]
    # typing, adding and moving stops leave an open list alone
    assert _at(reports, "spoken", "typing")["discover"]["refills"] == loaded
    assert _at(reports, "spoken", "planned")["discover"]["refills"] == loaded
    # a change of language words them again
    assert _at(reports, "plan-language", "ar")["discover"]["refills"] == [count + 1 for count in loaded]


# ----- final review of T4 -------------------------------------------------------------------------------


@needs_node
def test_final_f1_a_focus_in_the_itinerary_survives_a_change_of_language(reports: dict[str, Any]) -> None:
    moved = _at(reports, "focus-language", "moved")
    assert moved["active"] == f"stop-up-{SPHINX}" and _stops(moved) == [QAITBAY, SPHINX]
    end = _at(reports, "focus-language")
    assert end["language"]["lang"] == "fr" and end["active"] == f"stop-up-{SPHINX}"
    assert _stops(end) == [QAITBAY, SPHINX]


@needs_node
def test_final_f3_a_focus_on_a_locations_link_survives_another_landmarks_sources(
    reports: dict[str, Any],
) -> None:
    state = _at(reports, "focus-on-location-link")
    assert state["active"] == f"location-link-{SPHINX}"
    assert _place(state, QAITBAY)["sources"].startswith("Sources that can be quoted about it")


@needs_node
@pytest.mark.parametrize("name", ["broken-switch", "broken-start"])
def test_final_f2_a_failure_while_drawing_discovery_leaves_the_rest_of_the_page_drawn(
    reports: dict[str, Any], catalogs: dict[str, Catalog], name: str
) -> None:
    state = _at(reports, name)
    assert state["language"]["lang"] == "fr" and state["service"]["state"] == "ready"
    # the controls were refreshed after the failure: the chosen photograph can be identified
    assert not state["upload"]["identify_disabled"]
    assert state["discover"]["count"] == catalogs["fr"].messages["discover.unavailable"]
    assert state["service"]["text"] != catalogs["en"].messages["service.ready"]


# ----- static checks: storage, location, touch targets -----------------------------------------------------


def _css_rules() -> dict[str, str]:
    css = re.sub(r"/\*.*?\*/", "", (web_ui.STATIC_DIR / "app.css").read_text(encoding="utf-8"), flags=re.S)
    return {selector.strip(): body for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)}


def test_the_new_controls_are_touch_targets_and_the_lists_do_not_zoom() -> None:
    rules = _css_rules()
    for selector in (".select-input", ".place-source a,\n.source-list a"):
        assert re.search(r"min-height:\s*var\(--tap\)", rules[selector]), selector
    assert re.search(r"font-size:\s*1rem", rules[".select-input"])
    # every itinerary and card control is a .button (44 px) or a .text-button (44 px high)
    script = (web_ui.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'className: "button button-quiet stop-button"' in script
    assert "button ${inItinerary ? " in script


def test_the_itinerary_is_kept_in_memory_only_and_no_position_is_asked_for() -> None:
    script = (web_ui.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for forbidden in (
        "localStorage",
        "sessionStorage",
        "indexedDB",
        "document.cookie",
        "geolocation",
        "watchPosition",
    ):
        assert forbidden not in script
    page = (web_ui.STATIC_DIR / web_ui.INDEX_FILE).read_text(encoding="utf-8")
    assert 'maxlength="80"' in page and 'id="discover-query"' in page
    assert "const MAX_QUERY_CHARS = 80;" in script and "const MAX_STOPS = 20;" in script


def test_the_catalogs_name_every_kind_of_a_served_landmark(catalogs: dict[str, Catalog]) -> None:
    served = {"statue", "mortuary_temple", "rock_cut_temple", "fortress"}
    for locale, catalog in catalogs.items():
        kinds = {key.removeprefix("kind.") for key in catalog.messages if key.startswith("kind.")}
        assert kinds == served, locale
