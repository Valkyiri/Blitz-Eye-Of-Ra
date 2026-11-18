"""The partner page's guest guides, QR codes and figures (tourism product T6): ``static/portal.js`` runs
unmodified under Node.js (``tests/js/page_harness.js``, ``"snapshot": "portal"``) against answers of the
SYNTHETIC portal service (``tests/portal_world.py``, ``tests/guide_world.py``), taken from real requests.
SYNTHETIC edits (a tampered QR code, malformed and small figures, held answers) are labelled. Asserted: only
an administrator is offered approval and withdrawal, each after a confirmation that says what it does, and
the request names the versions shown; the QR code drawn on the page reads back as the guide's local address;
figures below 10 are never shown, even if a service sent one; nothing of one organisation or sign-in reaches
another. Skipped without Node.js."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from eye_of_ra.domain.guest_guides import GuestEvent
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import web_ui
from tests.conftest import REPO_ROOT
from tests.guide_world import QAITBAY, SPHINX, event, itinerary, link, made_guide, seed_counts
from tests.portal_world import PortalWorld, build_portal_world
from tests.qr_reader import read

NODE = shutil.which("node")
HARNESS = REPO_ROOT / "tests" / "js" / "page_harness.js"
OTHER = "org_" + "b" * 16
needs_node = pytest.mark.skipif(
    NODE is None, reason="Node.js is not installed: the page script cannot be executed"
)
pytestmark = pytest.mark.integration


def _ok(response: Any) -> dict[str, Any]:
    assert response.status_code < 300, response.text
    return {"status": response.status_code, "body": response.json() if response.content else None}


def _answer(response: Any) -> dict[str, Any]:
    return {"status": response.status_code, "body": response.json() if response.content else None}


def _routes_for(pw: PortalWorld, user: Any) -> dict[str, Any]:
    headers = pw.headers(user)
    org = f"/v1/portal/organisations/{pw.a.tenant_id}"
    routes: dict[str, Any] = {
        "/v1/portal/me": _ok(pw.client.get("/v1/portal/me", headers=headers)),
        "/v1/landmarks": _ok(pw.client.get("/v1/landmarks")),
        f"GET {org}": _ok(pw.client.get(org, headers=headers)),
    }
    for suffix in ("/members", "/itineraries", "/links", "/guides", "/audit", "/analytics"):
        routes[f"GET {org}{suffix}"] = _answer(pw.client.get(f"{org}{suffix}", headers=headers))
    return routes


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> dict[str, Any]:
    pw = build_portal_world(tmp_path_factory.mktemp("page-portal-guides"), registry)
    a = pw.a
    org = f"/v1/portal/organisations/{a.tenant_id}"
    route = itinerary(pw, a, (SPHINX, QAITBAY))
    draft = link(pw, a, route["itinerary_id"])
    bare = link(pw, a, None)
    guide = made_guide(pw, a, (SPHINX,))
    today = datetime.now(UTC).date()
    seed_counts(
        pw,
        guide,
        [
            # reports show days that have ended: yesterday and the day before
            ((today - timedelta(days=1)).isoformat(), GuestEvent.OPENED, None, 12),
            ((today - timedelta(days=1)).isoformat(), GuestEvent.LANDMARK_VIEWED, SPHINX, 15),
            ((today - timedelta(days=2)).isoformat(), GuestEvent.OPENED, None, 9),  # below 10: never shown
        ],
        today.isoformat(),
    )
    for _ in range(3):  # three local preview openings: a figure of 3, never shown
        assert event(pw, guide.code).status_code == 204
    locale_routes = {
        f"/static/locales/portal/{name}": {
            "status": 200,
            "body": json.loads((web_ui.PORTAL_LOCALES_DIR / name).read_text(encoding="utf-8")),
        }
        for name in web_ui.PORTAL_LOCALE_FILES
    }
    by_role = {
        role: {**locale_routes, **_routes_for(pw, getattr(a, role))} for role in ("admin", "editor", "viewer")
    }
    admin = by_role["admin"]
    qr_path = f"{org}/links/{guide.link_id}/qr"
    admin[f"GET {qr_path}"] = _ok(pw.client.get(qr_path, headers=pw.headers(a.admin)))
    by_role["editor"][f"GET {qr_path}"] = _ok(pw.client.get(qr_path, headers=pw.headers(a.editor)))
    approved = copy.deepcopy(admin[f"GET {org}/guides"]["body"])
    for item in approved:
        if item["link_id"] == draft["link_id"]:
            item.update(status="preview", guest_url=guide.url.replace(guide.code, "a" * 26), version=1)
    admin[f"PUT {org}/links/{draft['link_id']}/guide"] = {"status": 200, "body": approved[0]}
    admin[f"PUT {org}/links/{guide.link_id}/guide"] = {"status": 200, "body": approved[0]}
    first, last = (today - timedelta(days=7)).isoformat(), (today - timedelta(days=1)).isoformat()
    admin[f"GET {org}/analytics?from={first}&to={last}"] = _ok(
        pw.client.get(f"{org}/analytics?from={first}&to={last}", headers=pw.headers(a.admin))
    )
    # SYNTHETIC: a QR answer that names another address, and one whose modules are not a QR matrix
    tampered = copy.deepcopy(admin)
    tampered[f"GET {qr_path}"]["body"]["url"] = "https://evil.example/guide?x=" + guide.code
    broken = copy.deepcopy(admin)
    broken[f"GET {qr_path}"]["body"]["modules"] = ["1" * 33] * 32 + ["<svg onload=alert(1)>"]
    # SYNTHETIC: figures a defective service might send: small, malformed and foreign-looking
    small = copy.deepcopy(admin)
    small[f"GET {org}/analytics"]["body"]["figures"] = [
        {
            "day": last,
            "link_id": guide.link_id,
            "event": "opened",
            "landmark_id": None,
            "source": "synthetic",
            "count": 3,
        },
        {
            "day": "<b>",
            "link_id": guide.link_id,
            "event": "opened",
            "landmark_id": None,
            "source": "synthetic",
            "count": 50,
        },
        {
            "day": last,
            "link_id": guide.link_id,
            "event": "purchase",
            "landmark_id": None,
            "source": "synthetic",
            "count": 50,
        },
        {
            "day": last,
            "link_id": guide.link_id,
            "event": "opened",
            "landmark_id": None,
            "source": "tourists",
            "count": 50,
        },
        {
            "day": last,
            "link_id": guide.link_id,
            "event": "landmark_viewed",
            "landmark_id": None,
            "source": "synthetic",
            "count": 50,
        },
        {
            "day": last,
            "link_id": guide.link_id,
            "event": "opened",
            "landmark_id": None,
            "source": "synthetic",
            "count": 11,
        },
    ]
    # SYNTHETIC: one administrator of two organisations; A's QR code and figures arrive after B was opened
    switching = copy.deepcopy(admin)
    other_path = f"/v1/portal/organisations/{OTHER}"
    switching["/v1/portal/me"]["body"]["organisations"].append(
        {
            "tenant_id": OTHER,
            "display_name": "Synthetic Other (fictional)",
            "status": "active",
            "role": "admin",
        }
    )
    for key, answer in admin.items():
        if key.startswith(f"GET {org}") and "/qr" not in key and "?" not in key:
            switching[key.replace(org, other_path)] = copy.deepcopy(answer)
    switching[f"GET {other_path}"]["body"].update(tenant_id=OTHER, display_name="Synthetic Other (fictional)")
    switching[f"GET {other_path}/analytics"]["body"]["figures"] = []
    held_qr = copy.deepcopy(switching)
    held_qr[f"GET {qr_path}"] = {**held_qr[f"GET {qr_path}"], "hold": "qr"}
    # SYNTHETIC: a member's new role, and a withdrawal held on its way (post-fix review)
    admin[f"PUT {org}/members/{a.viewer.user_id}"] = {
        "status": 200,
        "body": {
            "user_id": a.viewer.user_id,
            "display_name": "x",
            "role": "editor",
            "created_at": "2026-11-17T00:00:00Z",
        },
    }
    held_withdraw = copy.deepcopy(admin)
    held_withdraw[f"PUT {org}/links/{guide.link_id}/guide"] = {
        **held_withdraw[f"PUT {org}/links/{guide.link_id}/guide"],
        "hold": "put",
    }
    busy = copy.deepcopy(admin)
    busy[f"PUT {org}/links/{draft['link_id']}/guide"] = {
        **busy[f"PUT {org}/links/{draft['link_id']}/guide"],
        "hold": "put",
    }
    held_figures = copy.deepcopy(switching)
    held_figures[f"GET {org}/analytics"] = {**held_figures[f"GET {org}/analytics"], "hold": "figures"}

    token = "dev1.synthetic.token"  # noqa: S105 - a synthetic, unsigned value the page only passes on
    sign_in = [["input", "signin-token", token], ["submit", "signin-form"]]
    open_org = ["click", f"open-{a.tenant_id}"]
    scenarios: list[dict[str, Any]] = [
        {
            "name": "admin",
            "routes": admin,
            "steps": [*sign_in, open_org, ["snapshot", "opened"], ["click", f"approve-{draft['link_id']}"]],
        },
        {
            "name": "declined",
            "routes": admin,
            "confirm": False,
            "steps": [
                *sign_in,
                open_org,
                ["click", f"approve-{draft['link_id']}"],
                ["click", f"withdraw-{guide.link_id}"],
            ],
        },
        {
            "name": "withdraw",
            "routes": admin,
            "steps": [*sign_in, open_org, ["click", f"withdraw-{guide.link_id}"]],
        },
        {"name": "editor", "routes": by_role["editor"], "steps": [*sign_in, open_org]},
        {
            "name": "busy-approve",
            "routes": held_withdraw,
            "steps": [
                *sign_in,
                open_org,
                ["click", f"withdraw-{guide.link_id}"],
                ["click", f"approve-{draft['link_id']}"],
                ["snapshot", "while-busy"],
                ["release", "put"],
            ],
        },
        {
            "name": "member-role",
            "routes": admin,
            "steps": [*sign_in, open_org, ["click", f"make-editor-{a.viewer.user_id}"]],
        },
        {
            "name": "figures-today",
            "routes": admin,
            "steps": [
                *sign_in,
                open_org,
                ["input", "figures-from", (today - timedelta(days=1)).isoformat()],
                ["input", "figures-to", today.isoformat()],
                ["submit", "figures-form"],
            ],
        },
        {
            "name": "busy",
            "routes": busy,
            "steps": [
                *sign_in,
                open_org,
                ["click", f"approve-{draft['link_id']}"],
                ["click", f"withdraw-{guide.link_id}"],
                ["snapshot", "while-busy"],
                ["release", "put"],
            ],
        },
        {"name": "viewer", "routes": by_role["viewer"], "steps": [*sign_in, open_org]},
        {
            "name": "qr",
            "routes": admin,
            "steps": [
                *sign_in,
                open_org,
                ["click", f"qr-{guide.link_id}"],
                ["snapshot", "shown"],
                ["click", "qr-download"],
                ["snapshot", "saved"],
                ["click", "qr-close"],
            ],
        },
        {
            "name": "qr-tampered",
            "routes": tampered,
            "steps": [*sign_in, open_org, ["click", f"qr-{guide.link_id}"]],
        },
        {
            "name": "qr-broken",
            "routes": broken,
            "steps": [*sign_in, open_org, ["click", f"qr-{guide.link_id}"]],
        },
        {
            "name": "qr-signout",
            "routes": admin,
            "steps": [*sign_in, open_org, ["click", f"qr-{guide.link_id}"], ["click", "signout-button"]],
        },
        {
            "name": "figures",
            "routes": admin,
            "steps": [
                *sign_in,
                open_org,
                ["submit", "figures-form"],
                ["snapshot", "default"],
                ["input", "figures-from", first],
                ["submit", "figures-form"],
                ["snapshot", "half"],
                ["input", "figures-to", last],
                ["submit", "figures-form"],
            ],
        },
        {"name": "figures-small", "routes": small, "steps": [*sign_in, open_org, ["submit", "figures-form"]]},
        {
            "name": "qr-switch",
            "routes": held_qr,
            "steps": [
                *sign_in,
                open_org,
                ["click", f"qr-{guide.link_id}"],
                ["click", f"open-{OTHER}"],
                ["release", "qr"],
            ],
        },
        {
            "name": "figures-switch",
            "routes": held_figures,
            "steps": [
                *sign_in,
                open_org,
                ["submit", "figures-form"],
                ["click", f"open-{OTHER}"],
                ["release", "figures"],
            ],
        },
        {
            "name": "arabic",
            "routes": admin,
            "steps": [
                *sign_in,
                open_org,
                ["change", "portal-language", "ar"],
                ["click", f"qr-{guide.link_id}"],
            ],
        },
    ]
    spec_path = tmp_path_factory.mktemp("page-portal-guides-spec") / "spec.json"
    spec_path.write_text(
        json.dumps(
            {
                "script": str(web_ui.STATIC_DIR / "portal.js"),
                "html": str(web_ui.STATIC_DIR / web_ui.PORTAL_FILE),
                "snapshot": "portal",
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
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    found: dict[str, Any] = {report["name"]: report for report in json.loads(completed.stdout)}
    for report in found.values():
        assert report["error"] is None, (report["name"], report["error"])
    found["_viewer"] = a.viewer.user_id
    found["_world"] = {
        "org": org,
        "draft": draft,
        "route": route,
        "bare": bare,
        "guide": guide,
        "first": first,
        "last": last,
    }
    return found


def _at(reports: dict[str, Any], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


def _item(state: dict[str, Any], link_id: str) -> dict[str, Any]:
    return dict(next(item for item in state["links"] if item["id"] == f"link-{link_id}"))


def _buttons(item: dict[str, Any]) -> list[str]:
    return [button["id"] for button in item["buttons"]]


def _changes(state: dict[str, Any]) -> list[tuple[str, str, Any]]:
    return [(r["method"], r["address"], r.get("json")) for r in state["requests"] if r["method"] != "GET"]


@needs_node
def test_only_an_administrator_is_offered_approval_and_withdrawal(reports: dict[str, Any]) -> None:
    world = reports["_world"]
    draft, bare, guide = world["draft"]["link_id"], world["bare"]["link_id"], world["guide"].link_id
    admin = _at(reports, "admin", "opened")
    assert "Guide: a draft. Guests see nothing of it." in _item(admin, draft)["text"]
    assert _buttons(_item(admin, draft)) == [f"edit-{draft}", f"delete-{draft}", f"approve-{draft}"]
    assert "Choose an itinerary for this link" in _item(admin, bare)["text"]
    assert f"approve-{bare}" not in _buttons(_item(admin, bare))  # nothing to approve without an itinerary
    approved = _item(admin, guide)
    assert "Guide: approved for guests on this computer (local preview). Not published." in approved["text"]
    assert world["guide"].url in approved["text"]
    assert _buttons(approved)[-2:] == [f"withdraw-{guide}", f"qr-{guide}"]
    for role in ("editor", "viewer"):
        state = _at(reports, role)
        for item in state["links"]:
            assert not any(b.startswith(("approve-", "withdraw-")) for b in _buttons(item)), (role, item)
            assert "Only an administrator can show a guide to guests." in item["text"]
        assert f"qr-{guide}" in _buttons(
            _item(state, guide)
        )  # every member may see the code of a guide shown
    labels = [
        b
        for item in admin["links"]
        for b in item["buttons"]
        if b["id"].startswith(("approve-", "withdraw-", "qr-"))
    ]
    assert labels and all(b["label"].startswith(b["text"]) for b in labels)


@needs_node
def test_an_approval_is_confirmed_and_names_the_versions_shown(reports: dict[str, Any]) -> None:
    world = reports["_world"]
    draft, route, org = world["draft"], world["route"], world["org"]
    state = _at(reports, "admin")
    assert len(state["confirms"]) == 1 and "Synthetic guide" in state["confirms"][0]
    assert "Nothing is published." in state["confirms"][0]
    assert _changes(state) == [
        (
            "PUT",
            f"{org}/links/{draft['link_id']}/guide",
            {"status": "preview", "link_version": draft["version"], "itinerary_version": route["version"]},
        )
    ]
    assert state["org_status"] == "The guide is approved for guests on this computer."
    declined = _at(reports, "declined")
    assert len(declined["confirms"]) == 2 and _changes(declined) == []  # a refused confirmation sends nothing
    withdrawn = _at(reports, "withdraw")
    assert _changes(withdrawn) == [
        ("PUT", f"{org}/links/{world['guide'].link_id}/guide", {"status": "disabled"})
    ]
    assert "Guests who open it will see that it is not available." in withdrawn["confirms"][0]


@needs_node
def test_the_qr_code_drawn_reads_back_as_the_guides_local_address(reports: dict[str, Any]) -> None:
    guide = reports["_world"]["guide"]
    shown = _at(reports, "qr", "shown")
    assert shown["visible"]["qr"] and shown["qr_title"] == "QR code of Synthetic guide"
    assert shown["active"] == "qr-title" and shown["qr_url"] == guide.url
    canvas = shown["qr_canvas"]
    assert canvas["role"] == "img" and canvas["label"] == f"QR code that opens {guide.url}"
    side = int(canvas["width"])
    assert side == int(canvas["height"]) and side % 8 == 0
    size = side // 8 - 8
    rows = [["0"] * size for _ in range(size)]
    assert canvas["draws"][0] == ["#ffffff", 0, 0, side, side]
    for colour, x, y, width, height in canvas["draws"][1:]:
        assert (colour, width, height) == ("#000000", 8, 8)
        rows[y // 8 - 4][x // 8 - 4] = "1"
    assert read(["".join(row) for row in rows]) == guide.url  # read back by a reader apart from the encoder
    saved = _at(reports, "qr", "saved")
    (download,) = saved["downloads"]  # a PNG named after the link's slug, from the canvas shown
    assert (
        re.fullmatch(r"guide-qr-g-[0-9a-f]{8}\.png", download["name"]) and download["href"] == "blob:preview"
    )
    closed = _at(reports, "qr")
    assert (
        not closed["visible"]["qr"]
        and closed["qr_canvas"] is None
        and closed["active"] == f"qr-{guide.link_id}"
    )


@needs_node
def test_a_qr_code_that_is_not_the_guides_local_address_is_not_drawn(reports: dict[str, Any]) -> None:
    for name in ("qr-tampered", "qr-broken"):
        state = _at(reports, name)
        assert not state["visible"]["qr"] and state["qr_canvas"] is None, name
        assert state["org_status"] == "The service's answer could not be read.", name
        assert state["forbidden"] == [] and "evil.example" not in json.dumps(state["links"]), name


@needs_node
def test_figures_are_shown_from_ten_with_totals_of_what_is_shown(reports: dict[str, Any]) -> None:
    world = reports["_world"]
    default = _at(reports, "figures", "default")
    assert default["visible"]["figures"] and default["figures_status"] == "The figures are shown."
    texts = [item["text"] for item in default["figures"]]
    assert len(texts) == 2 and all("Synthetic guide" in text for text in texts)
    assert any("Place opened: Great Sphinx of Giza" in text and "15" in text for text in texts)
    assert any("Guide opened" in text and "12" in text and "synthetic" in text for text in texts)
    # the 9 and the 3 are not in the total: only figures shown are added
    assert "Openings shown: 12. Guides with openings shown: 1." in default["figures_summary"]
    assert "After 90 days a figure is no longer shown" in default["figures_summary"]
    assert "local preview" not in " ".join(texts)  # the three local openings are below 10
    half = _at(reports, "figures", "half")
    assert (
        half["figures_status"]
        == "Give both days, the last one yesterday or earlier (UTC), or neither for the last 28 ended days."
    )
    addresses = [r["address"] for r in _at(reports, "figures")["requests"] if "/analytics" in r["address"]]
    assert addresses == [
        f"{world['org']}/analytics",
        f"{world['org']}/analytics?from={world['first']}&to={world['last']}",
    ]


@needs_node
def test_a_figure_below_ten_or_malformed_is_never_shown_even_if_sent(reports: dict[str, Any]) -> None:
    state = _at(reports, "figures-small")
    assert [item["text"].split(" · ")[-1] for item in state["figures"]] == ["synthetic"]
    assert "11" in state["figures"][0]["text"]
    assert state["forbidden"] == [] and "<b>" not in json.dumps(state["figures"])
    assert "Openings shown: 11" in state["figures_summary"]


@needs_node
def test_viewers_see_no_figures_and_editors_do(reports: dict[str, Any]) -> None:
    viewer = _at(reports, "viewer")
    assert not viewer["visible"]["figures"] and viewer["figures"] == []
    assert not any("/analytics" in r["address"] for r in viewer["requests"])
    editor = _at(reports, "editor")
    assert editor["visible"]["figures"]


@needs_node
def test_nothing_of_one_organisation_or_sign_in_reaches_another(reports: dict[str, Any]) -> None:
    qr = _at(reports, "qr-switch")
    assert (
        qr["org_title"] == "Synthetic Other (fictional)"
        and not qr["visible"]["qr"]
        and qr["qr_canvas"] is None
    )
    figures = _at(reports, "figures-switch")
    assert figures["org_title"] == "Synthetic Other (fictional)" and figures["figures"] == []
    assert figures["figures_status"] is None or "shown" not in figures["figures_status"]
    signed_out = _at(reports, "qr-signout")
    assert not signed_out["visible"]["org"] and signed_out["qr_canvas"] is None and not signed_out["qr_url"]


@needs_node
def test_guides_and_their_qr_code_in_arabic(reports: dict[str, Any]) -> None:
    state = _at(reports, "arabic")
    assert state["lang"] == "ar" and state["dir"] == "rtl"
    assert state["qr_title"] is not None and state["qr_title"].startswith("رمز QR الخاص بـ")
    guide = _item(state, reports["_world"]["guide"].link_id)
    assert "الدليل: موافَق عليه للزوار على هذا الحاسوب" in guide["text"]
    assert state["forbidden"] == []


@needs_node
def test_a_decision_asked_while_another_change_runs_is_refused_and_said_so(reports: dict[str, Any]) -> None:
    """T6 page review 2: a withdrawal asked while an approval is still on its way is not asked, not sent, and
    the page says that nothing was done, instead of dropping a confirmed decision silently."""
    world = reports["_world"]
    busy = _at(reports, "busy", "while-busy")
    assert len(busy["confirms"]) == 1  # only the approval was asked
    assert busy["org_status"] == (
        "Another change is still being made. Nothing was asked or sent; try again when it is done."
    )
    done = _at(reports, "busy")
    assert _changes(done) == [
        (
            "PUT",
            f"{world['org']}/links/{world['draft']['link_id']}/guide",
            {
                "status": "preview",
                "link_version": world["draft"]["version"],
                "itinerary_version": world["route"]["version"],
            },
        )
    ]


@needs_node
def test_the_focus_returns_to_the_link_after_a_decision(reports: dict[str, Any]) -> None:
    """T6 page review 3: the harness moves the focus only to an element that can take it, as a browser does;
    after an approval or a withdrawal the focus is on the link's item, which can."""
    world = reports["_world"]
    assert _at(reports, "admin")["active"] == f"link-{world['draft']['link_id']}"
    assert _at(reports, "withdraw")["active"] == f"link-{world['guide'].link_id}"


@needs_node
def test_an_approval_asked_while_a_withdrawal_runs_is_refused_and_said_so(reports: dict[str, Any]) -> None:
    busy = _at(reports, "busy-approve", "while-busy")
    assert len(busy["confirms"]) == 1 and "Withdraw" in busy["confirms"][0]
    assert busy["org_status"] == (
        "Another change is still being made. Nothing was asked or sent; try again when it is done."
    )
    assert [change[2]["status"] for change in _changes(_at(reports, "busy-approve"))] == ["disabled"]


@needs_node
def test_the_focus_returns_to_the_member_after_a_role_change(reports: dict[str, Any]) -> None:
    assert _at(reports, "member-role")["active"] == f"member-{reports['_viewer']}"


@needs_node
def test_a_last_day_that_has_not_ended_is_refused_by_the_page(reports: dict[str, Any]) -> None:
    """T6 post-fix finding 3: reports cover ended days; the page says so and sends nothing."""
    state = _at(reports, "figures-today")
    assert state["figures_status"] == (
        "Give both days, the last one yesterday or earlier (UTC), or neither for the last 28 ended days."
    )
    assert not any("/analytics" in request["address"] for request in state["requests"])
