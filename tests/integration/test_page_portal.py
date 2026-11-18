"""The partner portal's page (tourism product T5): ``static/portal.js`` runs unmodified under Node.js
(``tests/js/page_harness.js``, ``"snapshot": "portal"``) against answers of the SYNTHETIC portal service
(``tests/portal_world.py``), taken from real requests with real development tokens. SYNTHETIC edits (hostile
names, a conflict, an expired sign-in) are labelled. Asserted: the token stays in memory and goes only to the
portal routes of this origin; each role sees only what it may use; service text stays text; changes send the
right request; refusals and conflicts are worded in every language; Arabic is right to left. Skipped without
Node.js."""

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
from tests.portal_world import PortalWorld, build_portal_world

NODE = shutil.which("node")
HARNESS = REPO_ROOT / "tests" / "js" / "page_harness.js"
SPHINX, QAITBAY = "lm_great_sphinx", "lm_qaitbay_citadel"
MARKUP = '<img src=x onerror="alert(1)">'
needs_node = pytest.mark.skipif(
    NODE is None, reason="Node.js is not installed: the page script cannot be executed"
)
pytestmark = pytest.mark.integration

OTHER = "org_" + "b" * 16


@pytest.fixture(scope="module")
def catalogs() -> dict[str, Catalog]:
    return {locale.value: catalog for locale, catalog in read_catalogs(web_ui.PORTAL_LOCALES_DIR).items()}


def _ok(response: Any) -> dict[str, Any]:
    assert response.status_code < 300, response.text
    return {"status": response.status_code, "body": response.json() if response.content else None}


def _routes_for(pw: PortalWorld, user: Any) -> dict[str, Any]:
    headers = pw.headers(user)
    org = f"/v1/portal/organisations/{pw.a.tenant_id}"
    routes: dict[str, Any] = {
        "/v1/portal/me": _ok(pw.client.get("/v1/portal/me", headers=headers)),
        "/v1/landmarks": _ok(pw.client.get("/v1/landmarks")),
        f"GET {org}": _ok(pw.client.get(org, headers=headers)),
    }
    for suffix in ("/members", "/itineraries", "/links", "/guides", "/audit"):
        response = pw.client.get(f"{org}{suffix}", headers=headers)
        routes[f"GET {org}{suffix}"] = (
            _ok(response)
            if response.status_code == 200
            else {"status": response.status_code, "body": response.json()}
        )
    return routes


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> dict[str, Any]:
    pw = build_portal_world(tmp_path_factory.mktemp("page-portal"), registry)
    a = pw.a
    org = f"/v1/portal/organisations/{a.tenant_id}"
    created = pw.client.post(
        f"{org}/itineraries",
        headers=pw.headers(a.editor),
        json={
            "title": "Giza morning",
            "note": "Our guide meets you at the gate.",
            "stops": [SPHINX, QAITBAY],
        },
    ).json()
    pw.client.post(
        f"{org}/links",
        headers=pw.headers(a.editor),
        json={"slug": "giza", "label": "Giza with us", "itinerary_id": created["itinerary_id"]},
    )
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
    operator_routes = {
        **locale_routes,
        "/v1/portal/me": _ok(pw.client.get("/v1/portal/me", headers=pw.headers(pw.operator))),
        "/v1/landmarks": _ok(pw.client.get("/v1/landmarks")),
        "/v1/portal/operator/organisations": _ok(
            pw.client.get("/v1/portal/operator/organisations", headers=pw.headers(pw.operator))
        ),
    }
    unauthenticated = pw.client.get("/v1/portal/me", headers={"Authorization": "Bearer dev1.x.y"})
    refused = {"status": 401, "body": unauthenticated.json()}
    conflict = pw.client.put(
        f"{org}/itineraries/{created['itinerary_id']}",
        headers=pw.headers(a.editor),
        json={"title": "Stale", "stops": [SPHINX], "expected_version": 99},
    )
    stale = {"status": conflict.status_code, "body": conflict.json()}
    # SYNTHETIC: hostile names in every field the page writes
    hostile = copy.deepcopy(by_role["admin"])
    hostile["/v1/portal/me"]["body"]["display_name"] = f"Admin {MARKUP}"
    hostile["/v1/portal/me"]["body"]["organisations"][0]["display_name"] = f"Org {MARKUP}"
    hostile[f"GET {org}"]["body"].update(
        display_name=f"Org {MARKUP}", description=MARKUP, website="javascript:alert(2)"
    )
    hostile[f"GET {org}/itineraries"]["body"][0].update(title=f"Title {MARKUP}", note=MARKUP)
    hostile[f"GET {org}/members"]["body"][0]["display_name"] = f"Member {MARKUP}"
    hostile[f"GET {org}/links"]["body"][0]["label"] = f"Label {MARKUP}"
    # SYNTHETIC: one administrator of two organisations opens A, then B before A has answered (review N4)
    switching = copy.deepcopy(by_role["admin"])
    other_path = f"/v1/portal/organisations/{OTHER}"
    switching["/v1/portal/me"]["body"]["organisations"].append(
        {
            "tenant_id": OTHER,
            "display_name": "Synthetic Other (fictional)",
            "status": "active",
            "role": "admin",
        }
    )
    for key, route in by_role["admin"].items():
        if key.startswith(f"GET {org}"):
            switching[key.replace(org, other_path)] = copy.deepcopy(route)
    switching[f"GET {other_path}"]["body"].update(tenant_id=OTHER, display_name="Synthetic Other (fictional)")
    switching[f"GET {other_path}/itineraries"]["body"][0]["title"] = "Other plan"
    # the same administrator: A open, then B opened while B's member list is still on its way (final check)
    loading = copy.deepcopy(switching)
    loading[f"GET {other_path}/members"] = {**loading[f"GET {other_path}/members"], "hold": "members"}
    # a list that fails while an organisation opens leaves no half-loaded organisation (final check)
    broken = copy.deepcopy(by_role["admin"])
    broken[f"GET {org}/members"] = {
        "status": 500,
        "body": {"code": "internal_error", "detail": "x", "request_id": "x", "errors": []},
    }
    switching[f"GET {org}"] = {**switching[f"GET {org}"], "hold": "first"}
    races = _race_scenarios(by_role, operator_routes, refused, org, other_path)
    races += _postfix_scenarios(by_role, stale, org, other_path, refused)
    token = "dev1.synthetic.token"  # noqa: S105 - a synthetic, unsigned value the page only passes on
    sign_in = [["input", "signin-token", token], ["submit", "signin-form"]]
    open_org = ["click", f"open-{a.tenant_id}"]
    itinerary_id = created["itinerary_id"]
    scenarios: list[dict[str, Any]] = [
        {"name": "opened", "routes": by_role["admin"], "steps": []},
        {"name": "refused", "routes": {**by_role["admin"], "/v1/portal/me": refused}, "steps": sign_in},
        *(
            {"name": role, "routes": by_role[role], "steps": [*sign_in, ["snapshot", "signed-in"], open_org]}
            for role in ("admin", "editor", "viewer")
        ),
        {
            "name": "hostile",
            "routes": hostile,
            "steps": [*sign_in, open_org, ["click", f"preview-{itinerary_id}"]],
        },
        {
            "name": "create",
            "routes": {**by_role["editor"], f"POST {org}/itineraries": {"status": 201, "body": created}},
            "steps": [
                *sign_in,
                open_org,
                ["click", "itinerary-new"],
                ["snapshot", "form"],
                ["input", "itinerary-title", "Sunset at Qaitbay"],
                ["input", "itinerary-note", "Written by the agency."],
                ["select", "itinerary-picker", QAITBAY],
                ["click", "itinerary-add-stop"],
                ["select", "itinerary-picker", SPHINX],
                ["click", "itinerary-add-stop"],
                ["click", f"draft-up-{SPHINX}"],
                ["snapshot", "drafted"],
                ["submit", "itinerary-form"],
            ],
        },
        {
            "name": "conflict",
            "routes": {**by_role["editor"], f"PUT {org}/itineraries/{itinerary_id}": stale},
            "steps": [*sign_in, open_org, ["click", f"edit-{itinerary_id}"], ["submit", "itinerary-form"]],
        },
        {
            "name": "expired",
            "routes": {**by_role["editor"], f"GET {org}": refused},
            "steps": [*sign_in, open_org],
        },
        {
            "name": "arabic",
            "routes": by_role["admin"],
            "steps": [*sign_in, open_org, ["language", "ar"]],
        },
        {"name": "operator", "routes": operator_routes, "steps": sign_in},
        {
            "name": "switch",
            "routes": switching,
            "steps": [*sign_in, open_org, ["click", f"open-{OTHER}"], ["release", "first"]],
        },
        {
            "name": "loading",
            "routes": loading,
            "steps": [
                *sign_in,
                open_org,
                ["click", f"open-{OTHER}"],
                ["snapshot", "while-loading"],
                ["submit", "profile-form"],
                # a link typed and sent while B loads (its form is hidden then): nothing is sent
                ["input", "link-slug", "late-link"],
                ["submit", "link-form"],
                ["release", "members"],
            ],
        },
        {"name": "broken", "routes": broken, "steps": [*sign_in, open_org]},
        {
            "name": "enrol",
            "routes": {
                **operator_routes,
                f"PUT /v1/portal/operator/organisations/{a.tenant_id}/members/{pw.outsider.user_id}": {
                    "status": 201,
                    "body": {
                        "tenant_id": a.tenant_id,
                        "user_id": pw.outsider.user_id,
                        "role": "editor",
                        "created_at": "2026-11-17T00:00:00Z",
                    },
                },
            },
            "steps": [
                *sign_in,
                ["select", "enrol-org", a.tenant_id],
                ["input", "enrol-user", pw.outsider.user_id],
                ["select", "enrol-role", "editor"],
                ["submit", "enrol-form"],
            ],
        },
        {
            "name": "signout",
            "routes": by_role["viewer"],
            "steps": [*sign_in, open_org, ["click", "signout-button"]],
        },
        *races,
    ]
    for scenario in scenarios:
        if scenario["name"] == "arabic":
            for step in scenario["steps"]:
                if step[0] == "language":
                    step[0] = "change"
                    step[1:] = ["portal-language", "ar"]
    spec_path = tmp_path_factory.mktemp("page-portal-spec") / "spec.json"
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
    found["_pw"] = {
        "tenant": a.tenant_id,
        "itinerary": itinerary_id,
        "token": token,
        "outsider": pw.outsider.user_id,
    }
    return found


SECOND = "dev1.synthetic.second"  # a second synthetic, unsigned value
RENAMED = "Synthetic Tours A, renamed (fictional)"


def _held(route: dict[str, Any], key: str, **changes: Any) -> dict[str, Any]:
    """A copy of a canned answer that waits for a "release" step; SYNTHETIC changes to its body mark a newer
    answer."""
    held = copy.deepcopy(route)
    held["hold"] = key
    if changes:
        held["body"].update(changes)
    return held


def _race_scenarios(
    by_role: dict[str, dict[str, Any]],
    operator_routes: dict[str, Any],
    refused: dict[str, Any],
    org: str,
    other_path: str,
) -> list[dict[str, Any]]:
    """T5 final security review: answers held and released in a chosen order (no timing), for rapid switches
    between organisations, changes in flight, signing out, and signing in as someone else."""
    tenant = org.rsplit("/", 1)[-1]
    two = copy.deepcopy(by_role["admin"])
    two["/v1/portal/me"]["body"]["organisations"].append(
        {
            "tenant_id": OTHER,
            "display_name": "Synthetic Other (fictional)",
            "status": "active",
            "role": "admin",
        }
    )
    for key, route in by_role["admin"].items():
        if key.startswith(f"GET {org}"):
            two[key.replace(org, other_path)] = copy.deepcopy(route)
    two[f"GET {other_path}"]["body"].update(
        tenant_id=OTHER, display_name="Synthetic Other (fictional)", version=7
    )
    two[f"GET {other_path}/itineraries"]["body"][0]["title"] = "Other plan"
    # SYNTHETIC: a second person, a member of the other organisation only
    second_me = copy.deepcopy(by_role["viewer"]["/v1/portal/me"])
    second_me["body"].update(
        display_name="Synthetic second person (fictional)",
        organisations=[
            {
                "tenant_id": OTHER,
                "display_name": "Synthetic Other (fictional)",
                "status": "active",
                "role": "admin",
            }
        ],
    )
    first = [["input", "signin-token", "dev1.synthetic.token"], ["submit", "signin-form"]]
    second = [
        ["route", "/v1/portal/me", second_me],
        ["input", "signin-token", SECOND],
        ["submit", "signin-form"],
    ]
    open_a, open_other = ["click", f"open-{tenant}"], ["click", f"open-{OTHER}"]
    saved: dict[str, Any] = {"status": 200, "body": two[f"GET {org}"]["body"]}
    admin_saving: dict[str, Any] = {**by_role["admin"], f"PATCH {org}/profile": saved}
    saved_other = {"status": 200, "body": two[f"GET {other_path}"]["body"]}
    return [
        {
            # A, then the other, then A again; the answers come back newest first, then the oldest
            "name": "race-aba",
            "routes": {
                **two,
                f"GET {org}": _held(two[f"GET {org}"], "a1"),
                f"GET {other_path}": _held(two[f"GET {other_path}"], "b1"),
            },
            "steps": [
                *first,
                open_a,
                ["route", f"GET {org}", _held(two[f"GET {org}"], "a2", display_name=RENAMED)],
                open_other,
                open_a,
                ["release", "b1"],
                ["snapshot", "other-late"],
                ["release", "a2"],
                ["snapshot", "newest"],
                ["release", "a1"],
            ],
        },
        {
            # a change in A still running while the other is opened and changed
            "name": "race-save-switch",
            "routes": {
                **two,
                f"PATCH {org}/profile": {**saved, "hold": "save"},
                f"PATCH {other_path}/profile": saved_other,
            },
            "steps": [
                *first,
                open_a,
                ["input", "profile-name", "Renamed in A"],
                ["submit", "profile-form"],
                open_other,
                ["snapshot", "other-open"],
                ["release", "save"],
                ["snapshot", "released"],
                ["input", "profile-name", "Renamed in Other"],
                ["submit", "profile-form"],
            ],
        },
        {
            "name": "race-out-loading",
            "routes": {**by_role["admin"], f"GET {org}": _held(by_role["admin"][f"GET {org}"], "load")},
            "steps": [*first, open_a, ["click", "signout-button"], ["snapshot", "out"], ["release", "load"]],
        },
        {
            "name": "race-out-change",
            "routes": {**by_role["admin"], f"PATCH {org}/profile": {**saved, "hold": "save"}},
            "steps": [
                *first,
                open_a,
                ["input", "profile-name", "Renamed in A"],
                ["submit", "profile-form"],
                ["click", "signout-button"],
                ["snapshot", "out"],
                ["release", "save"],
            ],
        },
        {
            # the first person's answers arrive after the second person has signed in
            "name": "race-next-person",
            "routes": {**two, f"GET {org}/members": _held(two[f"GET {org}/members"], "members1")},
            "steps": [
                *first,
                open_a,
                ["click", "signout-button"],
                *second,
                ["snapshot", "second"],
                ["release", "members1"],
            ],
        },
        {
            # two sign-ins in a row: the first one's answer arrives last
            "name": "race-signin",
            "routes": {**two, "/v1/portal/me": _held(two["/v1/portal/me"], "me1")},
            "steps": [*first, *second, ["snapshot", "second"], ["release", "me1"]],
        },
        {
            # the first sign-in is refused, late, after the second one succeeded
            "name": "race-signin-refused",
            "routes": {**two, "/v1/portal/me": {**refused, "hold": "me1"}},
            "steps": [*first, *second, ["snapshot", "second"], ["release", "me1"]],
        },
        {
            # the operator's change ends after an administrator has signed in on the same page and made one
            "name": "race-operator",
            "routes": {
                **by_role["admin"],
                "/v1/portal/me": operator_routes["/v1/portal/me"],
                "/v1/portal/operator/organisations": operator_routes["/v1/portal/operator/organisations"],
                f"PUT /v1/portal/operator/organisations/{tenant}/status": {
                    "status": 200,
                    "body": {
                        **_first_of(operator_routes["/v1/portal/operator/organisations"], tenant),
                        "status": "suspended",
                    },
                    "hold": "act",
                },
                f"PATCH {org}/profile": saved,
            },
            "steps": [
                *first,
                ["click", f"status-{tenant}"],
                ["click", "signout-button"],
                ["route", "/v1/portal/me", by_role["admin"]["/v1/portal/me"]],
                *first,
                open_a,
                ["input", "profile-name", "Renamed by the administrator"],
                ["submit", "profile-form"],
                ["snapshot", "admin"],
                ["release", "act"],
            ],
        },
        {
            # the operator signs in again while the first sign-in's change is still on its way, and acts again
            "name": "race-operator-again",
            "routes": {
                **operator_routes,
                f"PUT /v1/portal/operator/organisations/{tenant}/status": {
                    "status": 200,
                    "body": {
                        **_first_of(operator_routes["/v1/portal/operator/organisations"], tenant),
                        "status": "suspended",
                    },
                    "hold": "act",
                },
            },
            "steps": [
                *first,
                ["click", f"status-{tenant}"],
                ["click", "signout-button"],
                *first,
                [
                    "route",
                    f"PUT /v1/portal/operator/organisations/{tenant}/status",
                    {
                        "status": 200,
                        "body": {
                            **_first_of(operator_routes["/v1/portal/operator/organisations"], tenant),
                            "status": "suspended",
                        },
                    },
                ],
                ["click", f"status-{tenant}"],
                ["snapshot", "again"],
                ["release", "act"],
            ],
        },
        {
            # A opened again while the role is lowered: nothing is offered before the new role is known
            "name": "race-role",
            "routes": by_role["admin"],
            "steps": [
                *first,
                open_a,
                ["route", f"GET {org}", _held(by_role["admin"][f"GET {org}"], "role", role="viewer")],
                open_a,
                ["snapshot", "reloading"],
                ["release", "role"],
            ],
        },
        *(
            {
                # the answer read again after a change lowers the role, or names one the page does not know
                "name": f"race-role-{name}",
                "routes": admin_saving,
                "steps": [
                    *first,
                    open_a,
                    [
                        "route",
                        f"GET {org}",
                        {"status": 200, "body": {**by_role["admin"][f"GET {org}"]["body"], "role": value}},
                    ],
                    ["input", "profile-name", "Renamed in A"],
                    ["submit", "profile-form"],
                ],
            }
            for name, value in (("lowered", "viewer"), ("unknown", "owner"))
        ),
        {
            # a second sign-in on the same page, without signing out: the first one's organisation goes
            "name": "race-resign",
            "routes": two,
            "steps": [
                *first,
                open_a,
                ["route", "/v1/portal/me", {**second_me, "hold": "me2"}],
                ["input", "signin-token", SECOND],
                ["submit", "signin-form"],
                ["snapshot", "checking"],
                ["release", "me2"],
            ],
        },
    ]


def _postfix_scenarios(
    by_role: dict[str, dict[str, Any]],
    stale: dict[str, Any],
    org: str,
    other_path: str,
    refused: dict[str, Any],
) -> list[dict[str, Any]]:
    """T5 final security review, post-fix findings: a profile form filled from an older version (N1), a
    profile conflict tried again (PF-2), a late catalogue of an ended sign-in (PF-3), and a save in the next
    organisation while the last one's is still on its way (PF-5)."""
    admin = by_role["admin"]
    first = [["input", "signin-token", "dev1.synthetic.token"], ["submit", "signin-form"]]
    open_a = ["click", f"open-{org.rsplit('/', 1)[-1]}"]
    editor = next(m["user_id"] for m in admin[f"GET {org}/members"]["body"] if m["role"] == "editor")
    itinerary = admin[f"GET {org}/itineraries"]["body"][0]["itinerary_id"]
    newer = {
        "status": 200,
        "body": {
            **admin[f"GET {org}"]["body"],
            "version": 2,
            "description": "Changed by a colleague (synthetic)",
        },
    }
    ok_profile = {"status": 200, "body": newer["body"]}
    two = copy.deepcopy(admin)
    two["/v1/portal/me"]["body"]["organisations"].append(
        {
            "tenant_id": OTHER,
            "display_name": "Synthetic Other (fictional)",
            "status": "active",
            "role": "admin",
        }
    )
    for key, route in admin.items():
        if key.startswith(f"GET {org}"):
            two[key.replace(org, other_path)] = copy.deepcopy(route)
    two[f"GET {other_path}"]["body"].update(
        tenant_id=OTHER, display_name="Synthetic Other (fictional)", version=7
    )
    described = copy.deepcopy(two)
    described[f"GET {other_path}"]["body"].update(
        description="Other's description (synthetic)", website="https://other.example"
    )
    described[f"PATCH {other_path}/profile"] = {"status": 200, "body": described[f"GET {other_path}"]["body"]}
    member_change = {"status": 200, "body": {"tenant_id": "x", "user_id": editor, "role": "viewer"}}
    return [
        {
            # N1: the person types in the profile form while a member change is on its way; the organisation
            # read again (a colleague changed it) does not refill the form under their typing, and the save is
            # sent against the version the form was filled from: a conflict, never an overwrite
            "name": "postfix-form-version",
            "routes": {**admin, f"PUT {org}/members/{editor}": {**member_change, "hold": "member"}},
            "steps": [
                *first,
                open_a,
                ["click", f"make-viewer-{editor}"],
                ["route", f"GET {org}", newer],
                ["focus", "profile-name"],
                ["input", "profile-name", "Typed during the change"],
                ["release", "member"],
                ["route", f"PATCH {org}/profile", stale],
                ["submit", "profile-form"],
            ],
        },
        {
            # PF-2: a profile conflict reads the organisation again; trying again sends its new version
            "name": "postfix-profile-conflict",
            "routes": {**admin, f"PATCH {org}/profile": stale},
            "steps": [
                *first,
                open_a,
                ["route", f"GET {org}", newer],
                ["focus", "profile-name"],
                ["input", "profile-name", "Mine"],
                ["submit", "profile-form"],
                ["snapshot", "conflict"],
                ["route", f"PATCH {org}/profile", ok_profile],
                ["input", "profile-name", "Mine again"],
                ["submit", "profile-form"],
            ],
        },
        {
            # last check N2: text typed while the organisation is read again after a conflict is kept, and the
            # form keeps the version it was filled from (sent again: another conflict, never an overwrite)
            "name": "last-typing-after-conflict",
            "routes": {**admin, f"PATCH {org}/profile": stale},
            "steps": [
                *first,
                open_a,
                ["route", f"GET {org}", {**newer, "hold": "reread"}],
                ["focus", "profile-name"],
                ["input", "profile-name", "Mine"],
                ["submit", "profile-form"],
                ["input", "profile-name", "Typed while it was read again"],
                ["release", "reread"],
                ["submit", "profile-form"],
            ],
        },
        {
            # last check R1: Save pressed again while the organisation is read again after a conflict is not
            # sent; the text typed then is still kept, and sent once the page is free
            "name": "last-save-during-reread",
            "routes": {**admin, f"PATCH {org}/profile": stale},
            "steps": [
                *first,
                open_a,
                ["route", f"GET {org}", {**newer, "hold": "reread"}],
                ["focus", "profile-name"],
                ["input", "profile-name", "Mine"],
                ["submit", "profile-form"],
                ["input", "profile-name", "Typed while it was read again"],
                ["submit", "profile-form"],
                ["release", "reread"],
                ["submit", "profile-form"],
            ],
        },
        {
            # last check N3: an itinerary's conflict does not refill the profile form under the typing
            "name": "last-other-conflict",
            "routes": {
                **admin,
                f"PUT {org}/itineraries/{itinerary}": stale,
                f"PATCH {org}/profile": ok_profile,
            },
            "steps": [
                *first,
                open_a,
                ["click", f"edit-{itinerary}"],
                ["focus", "profile-name"],
                ["input", "profile-name", "Unsaved name"],
                ["submit", "itinerary-form"],
                ["submit", "profile-form"],
            ],
        },
        {
            # last check N7: the sign-in is refused while a conflict reads the organisation again: signed out
            "name": "last-reread-refused",
            "routes": {**admin, f"PATCH {org}/profile": stale},
            "steps": [
                *first,
                open_a,
                ["route", f"GET {org}", refused],
                ["input", "profile-name", "Mine"],
                ["submit", "profile-form"],
            ],
        },
        {
            # PF-3: the first sign-in's catalogue fails late, after a second sign-in read its own
            "name": "postfix-catalogue",
            "routes": {
                **admin,
                "/v1/landmarks": {"status": 500, "body": {"code": "internal_error"}, "hold": "lm"},
            },
            "steps": [
                *first,
                ["route", "/v1/landmarks", admin["/v1/landmarks"]],
                *first,
                ["release", "lm"],
                open_a,
                ["click", "itinerary-new"],
            ],
        },
        {
            # final Chromium check: the focus stays in A's profile form while B is opened (a click on
            # Safari does not move it); B's form is filled all the same: a new name sends only the name
            "name": "final-switch-focus-in-form",
            "routes": described,
            "steps": [
                *first,
                open_a,
                ["focus", "profile-description"],
                ["tap", f"open-{OTHER}"],
                ["input", "profile-name", "Other, renamed"],
                ["submit", "profile-form"],
            ],
        },
        {
            # closeout: the administrator's answer about A arrives after a viewer signed in on the same
            # page and opened A too: it is dropped; no administrator list or control reaches the viewer
            "name": "closeout-same-org-next-sign-in",
            "routes": {**admin, f"GET {org}": {**admin[f"GET {org}"], "hold": "old"}},
            "steps": [
                *first,
                open_a,
                ["click", "signout-button"],
                ["route", "/v1/portal/me", by_role["viewer"]["/v1/portal/me"]],
                ["route", f"GET {org}", by_role["viewer"][f"GET {org}"]],
                *first,
                open_a,
                ["snapshot", "viewer"],
                ["release", "old"],
            ],
        },
        {
            # PF-5: A's save still on its way, B opened and saved: B's save is not kept waiting
            "name": "postfix-save-both",
            "routes": {
                **two,
                f"PATCH {org}/profile": {"status": 200, "body": two[f"GET {org}"]["body"], "hold": "save"},
                f"PATCH {other_path}/profile": {"status": 200, "body": two[f"GET {other_path}"]["body"]},
            },
            "steps": [
                *first,
                open_a,
                ["input", "profile-name", "Renamed in A"],
                ["submit", "profile-form"],
                ["click", f"open-{OTHER}"],
                ["input", "profile-name", "Renamed in Other"],
                ["submit", "profile-form"],
                ["snapshot", "both"],
                ["release", "save"],
            ],
        },
    ]


def _first_of(route: dict[str, Any], tenant: str) -> dict[str, Any]:
    return dict(next(item for item in route["body"] if item["tenant_id"] == tenant))


def _since(state: dict[str, Any], before: dict[str, Any]) -> list[dict[str, Any]]:
    return list(state["requests"][len(before["requests"]) :])


def _at(reports: dict[str, Any], name: str, at: str = "end") -> dict[str, Any]:
    return dict(reports[name]["snapshots"][at])


@needs_node
def test_before_sign_in_only_the_sign_in_is_shown(reports: dict[str, Any]) -> None:
    state = _at(reports, "opened")
    assert state["visible"]["signin"] and not state["visible"]["orgs"] and not state["visible"]["org"]
    assert not state["visible"]["operator"] and not state["visible"]["signout-button"]
    # nothing is asked of the portal before a token is given
    assert [r["address"] for r in state["requests"] if r["address"].startswith("/v1/")] == []


@needs_node
def test_the_token_stays_in_memory_and_goes_only_to_the_portal_routes(reports: dict[str, Any]) -> None:
    state = _at(reports, "admin")
    token = reports["_pw"]["token"]
    assert state["token_field"] == ""  # emptied as soon as it is read
    for sent in state["requests"]:
        if sent["address"].startswith("/v1/portal/"):
            assert sent["authorization"] == f"Bearer {token}" and sent["credentials"] == "omit"
        else:
            assert sent["authorization"] is None, sent["address"]  # catalogs and the public landmark list
        assert sent["address"].startswith("/") and not sent["address"].startswith("//")


@needs_node
def test_a_refused_token_is_forgotten(reports: dict[str, Any], catalogs: dict[str, Catalog]) -> None:
    state = _at(reports, "refused")
    assert state["signin_status"] == catalogs["en"].messages["signin.refused"]
    assert not state["visible"]["orgs"] and state["token_field"] == ""
    assert [r["address"] for r in state["requests"] if r["address"].startswith("/v1/")] == ["/v1/portal/me"]


@needs_node
def test_each_role_sees_only_what_it_may_use(reports: dict[str, Any]) -> None:
    admin, editor, viewer = (_at(reports, role) for role in ("admin", "editor", "viewer"))
    assert admin["visible"]["profile-form"] and admin["visible"]["audit"] and admin["visible"]["members"]
    assert admin["members"] and all(m["buttons"] for m in admin["members"])
    assert not editor["visible"]["profile-form"] and not editor["visible"]["audit"]
    assert editor["visible"]["members"]
    assert all(m["buttons"] == [] for m in editor["members"])
    assert editor["visible"]["itinerary-new-row"] and editor["visible"]["link-form"]
    assert not viewer["visible"]["members"] and not viewer["visible"]["itinerary-new-row"]
    assert not viewer["visible"]["link-form"] and not viewer["visible"]["audit"]
    assert [b["text"] for b in viewer["itineraries"][0]["buttons"]] == ["Preview"]
    # the page never asks for what the role cannot see
    asked = {
        r["address"].rsplit("/", 1)[-1]
        for r in viewer["requests"]
        if r["address"].startswith("/v1/portal/organisations")
    }
    assert "members" not in asked and "audit" not in asked


@needs_node
def test_every_control_name_starts_with_its_visible_label(reports: dict[str, Any]) -> None:
    checked = 0
    for name in ("admin", "editor", "viewer", "operator", "arabic", "create"):
        for at in reports[name]["snapshots"]:
            state = _at(reports, name, at)
            for section in ("orgs", "members", "itineraries", "stops", "links", "operator"):
                for item in state[section]:
                    for button in item["buttons"]:
                        if button["label"]:
                            assert button["label"].startswith(button["text"]), (name, button)
                            checked += 1
    assert checked > 20


@needs_node
def test_service_text_stays_text_and_unsafe_addresses_are_not_links(reports: dict[str, Any]) -> None:
    state = _at(reports, "hostile")
    assert (
        state["forbidden"] == []
        and state["images"] == 0
        and state["styles"] == 0
        and state["links_out"] == []
    )
    assert MARKUP in state["org_title"] and MARKUP in state["preview"] and MARKUP in state["orgs_who"]
    assert "javascript:alert(2)" in state["profile"]  # shown as text, never as a link


@needs_node
def test_a_new_itinerary_is_drafted_and_sent_as_typed(reports: dict[str, Any]) -> None:
    form = _at(reports, "create", "form")
    assert form["visible"]["itinerary-form"] and form["active"] == "itinerary-form-title"
    landmarks = {value for value, _label in form["picker"]}
    assert {SPHINX, QAITBAY} <= landmarks and all(value.startswith("lm_") for value in landmarks)
    drafted = _at(reports, "create", "drafted")
    assert [item["text"].split(". ", 1)[1].split(" ")[0] for item in drafted["stops"]][:1] == ["Great"]
    assert drafted["active"] == f"draft-remove-{SPHINX}" or drafted["active"].startswith("draft-")
    end = _at(reports, "create")
    posted = [r for r in end["requests"] if r["method"] == "POST"]
    assert len(posted) == 1 and posted[0]["json"] == {
        "title": "Sunset at Qaitbay",
        "note": "Written by the agency.",
        "stops": [SPHINX, QAITBAY],
    }
    assert end["org_status"] == "The itinerary is saved as a draft."


@needs_node
def test_a_conflict_and_an_expired_sign_in_are_worded(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    conflict = _at(reports, "conflict")
    assert conflict["org_status"] == catalogs["en"].messages["error.conflict_edited_since"]
    put = [r for r in conflict["requests"] if r["method"] == "PUT"]
    assert put and put[0]["json"]["expected_version"] == 1
    expired = _at(reports, "expired")
    assert expired["signin_status"] == catalogs["en"].messages["signin.expired"]
    assert not expired["visible"]["orgs"] and not expired["visible"]["signout-button"]


@needs_node
def test_arabic_is_right_to_left_and_keeps_the_open_organisation(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    state = _at(reports, "arabic")
    assert (state["lang"], state["dir"]) == ("ar", "rtl")
    assert state["visible"]["portal-draft"] and state["visible"]["org"]
    assert state["translated"]["profile.title"] == catalogs["ar"].messages["profile.title"]
    role_text = catalogs["ar"].messages["org.role"]
    assert isinstance(role_text, str) and state["org_role"].startswith(role_text.split("{")[0].strip())


@needs_node
def test_the_operator_sees_names_and_statuses_only(reports: dict[str, Any]) -> None:
    state = _at(reports, "operator")
    assert state["visible"]["operator"] and len(state["operator"]) == 2
    assert all(item["buttons"][0]["text"] == "Suspend" for item in state["operator"])
    asked = [r["address"] for r in state["requests"] if r["address"].startswith("/v1/portal/")]
    assert asked == ["/v1/portal/me", "/v1/portal/operator/organisations"]


@needs_node
def test_only_the_operator_adds_a_member(reports: dict[str, Any], catalogs: dict[str, Catalog]) -> None:
    """Review finding M3: an organisation's administrators change roles and remove members; adding one is the
    platform's, from the operator's own form."""
    state = _at(reports, "enrol")
    tenant, outsider = reports["_pw"]["tenant"], reports["_pw"]["outsider"]
    put = [r for r in state["requests"] if r["method"] == "PUT"]
    assert [(r["address"], r["json"]) for r in put] == [
        (f"/v1/portal/operator/organisations/{tenant}/members/{outsider}", {"role": "editor"})
    ]
    assert put[0]["authorization"].startswith("Bearer ") and put[0]["credentials"] == "omit"
    assert state["operator_status"] == catalogs["en"].messages["operator.enrolled"]
    page = _asset(web_ui.PORTAL_FILE)
    assert 'id="member-form"' not in page and 'id="member-user"' not in page  # no add form for a tenant


@needs_node
def test_organisations_are_told_apart_and_the_audit_names_the_platform(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    admin = _at(reports, "admin")
    tenant = reports["_pw"]["tenant"]
    assert all(tenant in item["text"] for item in admin["orgs"])  # the identifier beside the name (M3)
    messages = catalogs["en"].messages
    texts = [item["text"] for item in admin["audit"]]
    seeded = [text for text in texts if str(messages["audit.platform"]) in text]
    assert len(seeded) == 4  # the seed: the organisation and its three members, by the command line
    assert any(f"{messages['audit.value']} {messages['role.admin']}" in text for text in seeded)


@needs_node
def test_a_late_answer_never_mixes_two_organisations(reports: dict[str, Any]) -> None:
    """Post-fix review N4: A's answer arriving after B was opened is dropped; the page shows B only, and
    nothing of A is asked for after the switch."""
    state = _at(reports, "switch")
    tenant = reports["_pw"]["tenant"]
    assert state["org_title"] == "Synthetic Other (fictional)"
    assert OTHER in (state["org_role"] or "") and tenant not in (state["org_role"] or "")
    assert [item["text"].split(" ")[0] for item in state["itineraries"]][:1] == ["Other"]
    asked = [
        r["address"]
        for r in state["requests"]
        if r["address"].startswith(f"/v1/portal/organisations/{tenant}/")
    ]
    assert asked == []  # A's lists were never fetched: its answer came after B was opened


@needs_node
def test_nothing_of_the_last_organisation_can_be_acted_on_while_the_next_loads(
    reports: dict[str, Any],
) -> None:
    """Final check of N4: while B loads, A is no longer on the page (no title, list or button of A), a form
    sent in that time sends nothing, and B appears whole once its lists have arrived."""
    during = _at(reports, "loading", "while-loading")
    assert not during["visible"]["org"] and not during["org_title"]
    assert during["members"] == [] and during["itineraries"] == [] and during["links"] == []
    end = _at(reports, "loading")
    assert [r for r in end["requests"] if r["method"] != "GET"] == []
    assert end["org_title"] == "Synthetic Other (fictional)" and OTHER in (end["org_role"] or "")
    assert [item["text"].split(" ")[0] for item in end["itineraries"]][:1] == ["Other"]


@needs_node
def test_an_organisation_that_fails_to_load_is_not_shown(reports: dict[str, Any]) -> None:
    state = _at(reports, "broken")
    assert not state["visible"]["org"] and not state["org_title"] and state["signin_status"]


@needs_node
def test_signing_out_forgets_everything(reports: dict[str, Any], catalogs: dict[str, Catalog]) -> None:
    state = _at(reports, "signout")
    assert not state["visible"]["orgs"] and not state["visible"]["org"]
    # nothing of the organisation stays in the page, not even hidden (browser check of T5)
    assert state["orgs"] == [] and state["members"] == [] and state["itineraries"] == []
    assert state["links"] == [] and state["audit"] == [] and state["operator"] == []
    assert not state["orgs_who"] and not state["org_title"] and not state["profile"]
    assert (
        state["signin_status"] == catalogs["en"].messages["signin.out"] and state["active"] == "signin-token"
    )


# ----- T5 final security review: races released in a chosen order -----------------------------------------


def _shown(state: dict[str, Any], *, orgs: bool = True) -> str:
    """Every text of the page's sections, hidden or not, as one string; ``orgs=False`` leaves out the list
    of the caller's organisations (which names every one of them) and keeps what an open one shows."""
    parts = [
        state["org_title"] or "",
        state["org_role"] or "",
        state["profile"] or "",
        state["orgs_who"] or "",
    ]
    sections = ("orgs", "members", "itineraries", "links", "audit", "operator", "stops")
    for section in sections if orgs else sections[1:]:
        parts.extend(item["text"] for item in state[section])
    return " | ".join(parts)


@needs_node
def test_rapid_switches_show_only_the_newest_answer_of_the_open_organisation(reports: dict[str, Any]) -> None:
    tenant = reports["_pw"]["tenant"]
    late = _at(reports, "race-aba", "other-late")
    assert not late["visible"]["org"] and "Other" not in _shown(late, orgs=False) and not late["org_title"]
    newest = _at(reports, "race-aba", "newest")
    assert newest["org_title"] == RENAMED and tenant in (newest["org_role"] or "")
    end = _at(reports, "race-aba")
    # the oldest answer about A came last and was dropped: it was for an opening that was no longer the page's
    assert end["org_title"] == RENAMED and "Other" not in _shown(end, orgs=False)
    lists = [r["address"] for r in end["requests"] if r["address"].startswith("/v1/portal/organisations/")]
    assert lists.count(f"/v1/portal/organisations/{tenant}/itineraries") == 1
    assert not any(address.startswith(f"/v1/portal/organisations/{OTHER}/") for address in lists)
    assert [r for r in end["requests"] if r["method"] != "GET"] == []


@needs_node
def test_a_change_goes_to_the_organisation_shown_and_ends_with_its_view(reports: dict[str, Any]) -> None:
    tenant = reports["_pw"]["tenant"]
    opened = _at(reports, "race-save-switch", "other-open")
    assert opened["org_title"] == "Synthetic Other (fictional)" and opened["visible"]["profile-form"]
    released = _at(reports, "race-save-switch", "released")
    # A's change ended after the switch: nothing of it is said under the other organisation, and nothing more
    # is asked about A
    assert released["org_title"] == "Synthetic Other (fictional)" and not released["org_status"]
    assert [r for r in _since(released, opened) if f"/organisations/{tenant}" in r["address"]] == []
    end = _at(reports, "race-save-switch")
    patches = [(r["address"], r["json"]) for r in end["requests"] if r["method"] == "PATCH"]
    assert patches == [
        (
            f"/v1/portal/organisations/{tenant}/profile",
            {"display_name": "Renamed in A", "expected_version": 1},
        ),
        (
            f"/v1/portal/organisations/{OTHER}/profile",
            {"display_name": "Renamed in Other", "expected_version": 7},
        ),
    ]


@needs_node
@pytest.mark.parametrize("name", ["race-out-loading", "race-out-change"])
def test_nothing_of_a_signed_out_page_runs_on(
    reports: dict[str, Any], catalogs: dict[str, Catalog], name: str
) -> None:
    out, end = _at(reports, name, "out"), _at(reports, name)
    assert _since(end, out) == []  # no request after signing out, not even the end of the change
    assert not end["visible"]["org"] and not end["visible"]["orgs"] and _shown(end) == " | ".join([""] * 4)
    assert end["signin_status"] == catalogs["en"].messages["signin.out"] and not end["org_status"]


@needs_node
def test_the_next_person_sees_nothing_of_the_last(reports: dict[str, Any]) -> None:
    tenant = reports["_pw"]["tenant"]
    second, end = _at(reports, "race-next-person", "second"), _at(reports, "race-next-person")
    for state in (second, end):
        assert "Synthetic second person" in (state["orgs_who"] or "")
        assert tenant not in _shown(state) and "Synthetic Tours A" not in _shown(state)
        assert not state["visible"]["org"]
    assert _since(end, second) == []
    signed_in = [r for r in end["requests"] if r["address"].startswith("/v1/portal/")]
    after = signed_in[[r["authorization"] for r in signed_in].index(f"Bearer {SECOND}") :]
    assert all(r["authorization"] == f"Bearer {SECOND}" for r in after)


@needs_node
@pytest.mark.parametrize("name", ["race-signin", "race-signin-refused"])
def test_a_late_answer_to_an_earlier_sign_in_changes_nothing(
    reports: dict[str, Any], catalogs: dict[str, Catalog], name: str
) -> None:
    tenant = reports["_pw"]["tenant"]
    second, end = _at(reports, name, "second"), _at(reports, name)
    for state in (second, end):
        assert state["visible"]["orgs"] and "Synthetic second person" in (state["orgs_who"] or "")
        assert tenant not in _shown(state)
    assert end["signin_status"] == catalogs["en"].messages["signin.done"]
    assert _since(end, second) == []


@needs_node
def test_the_operators_late_change_never_reaches_the_next_sign_in(reports: dict[str, Any]) -> None:
    tenant = reports["_pw"]["tenant"]
    admin, end = _at(reports, "race-operator", "admin"), _at(reports, "race-operator")
    # the operator's change still running does not keep the next person from making theirs
    patches = [r for r in admin["requests"] if r["method"] == "PATCH"]
    assert [r["address"] for r in patches] == [f"/v1/portal/organisations/{tenant}/profile"]
    assert patches[0]["authorization"] == "Bearer dev1.synthetic.token"
    # and its end asks nothing more (no operator list fetched with the next person's token) and shows nothing
    assert _since(end, admin) == []
    assert not end["visible"]["operator"] and end["operator"] == [] and not end["operator_status"]
    assert end["org_title"] == admin["org_title"] and end["org_title"]


@needs_node
def test_an_operator_signed_in_again_is_not_kept_waiting_by_the_last_sign_in(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    tenant = reports["_pw"]["tenant"]
    again, end = _at(reports, "race-operator-again", "again"), _at(reports, "race-operator-again")
    status = f"/v1/portal/operator/organisations/{tenant}/status"
    assert [r["address"] for r in again["requests"] if r["method"] == "PUT"] == [status, status]
    assert again["operator_status"] == catalogs["en"].messages["operator.suspended"]
    # the first sign-in's change, ending last, asks and says nothing more
    assert _since(end, again) == [] and end["operator_status"] == again["operator_status"]


@needs_node
def test_controls_wait_for_the_role_of_the_new_answer(reports: dict[str, Any]) -> None:
    reloading, end = _at(reports, "race-role", "reloading"), _at(reports, "race-role")
    assert not reloading["visible"]["org"] and reloading["members"] == [] and reloading["audit"] == []
    assert end["visible"]["org"] and not end["visible"]["members"] and not end["visible"]["audit"]
    assert not end["visible"]["profile-form"] and not end["visible"]["itinerary-new-row"]
    assert not end["visible"]["link-form"]
    assert [b["text"] for b in end["itineraries"][0]["buttons"]] == ["Preview"]


@needs_node
@pytest.mark.parametrize("name", ["race-role-lowered", "race-role-unknown"])
def test_a_lower_or_unknown_role_read_again_keeps_nothing_of_the_higher_one(
    reports: dict[str, Any], name: str
) -> None:
    end = _at(reports, name)
    assert end["visible"]["org"] and end["org_status"] == "The profile is saved."
    # the member list and the audit log of the administrator are gone, not only hidden
    assert end["members"] == [] and end["audit"] == []
    assert (
        not end["visible"]["members"] and not end["visible"]["audit"] and not end["visible"]["profile-form"]
    )
    if name == "race-role-unknown":  # a role the page does not know grants nothing
        assert end["itineraries"] == [] and not end["visible"]["link-form"]


@needs_node
def test_signing_in_again_starts_from_nothing(reports: dict[str, Any]) -> None:
    tenant = reports["_pw"]["tenant"]
    checking, end = _at(reports, "race-resign", "checking"), _at(reports, "race-resign")
    # while the second sign-in is checked, nothing of the first one's organisation is on the page
    assert not checking["visible"]["org"] and not checking["visible"]["orgs"]
    assert _shown(checking) == " | ".join([""] * 4)
    assert "Synthetic second person" in (end["orgs_who"] or "") and tenant not in _shown(end)
    assert not end["visible"]["org"]
    sent = [r for r in end["requests"] if r["address"].startswith("/v1/portal/")]
    after = sent[[r["authorization"] for r in sent].index(f"Bearer {SECOND}") :]
    assert all(r["authorization"] == f"Bearer {SECOND}" for r in after)


@needs_node
def test_a_profile_form_filled_from_an_older_version_is_saved_against_it(reports: dict[str, Any]) -> None:
    """N1: the organisation was read again (version 2, a colleague's description) while the person typed in
    the profile form; the form is not refilled under their typing, and the save names version 1, so the
    service answers with a conflict instead of overwriting the colleague's description."""
    end = _at(reports, "postfix-form-version")
    patches = [r["json"] for r in end["requests"] if r["method"] == "PATCH"]
    assert len(patches) == 1 and patches[0]["expected_version"] == 1
    assert patches[0]["display_name"] == "Typed during the change"


@needs_node
def test_a_profile_conflict_reads_the_organisation_again_so_that_trying_again_works(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    conflict = _at(reports, "postfix-profile-conflict", "conflict")
    assert conflict["org_status"] == catalogs["en"].messages["error.conflict_edited_since"]
    assert "Changed by a colleague (synthetic)" in (conflict["profile"] or "")
    end = _at(reports, "postfix-profile-conflict")
    versions = [r["json"]["expected_version"] for r in end["requests"] if r["method"] == "PATCH"]
    assert versions == [1, 2] and end["org_status"] == "The profile is saved."


@needs_node
def test_text_typed_while_a_conflict_is_read_again_is_kept(reports: dict[str, Any]) -> None:
    """Last check N2: the person typed in the profile form while the organisation was read again; the form is
    not refilled under them, and their text is sent again against the version it was filled from."""
    end = _at(reports, "last-typing-after-conflict")
    patches = [r["json"] for r in end["requests"] if r["method"] == "PATCH"]
    assert [p["expected_version"] for p in patches] == [1, 1]
    assert patches[1]["display_name"] == "Typed while it was read again"


@needs_node
def test_a_save_pressed_while_the_page_is_busy_does_not_lose_the_text(reports: dict[str, Any]) -> None:
    """Last check R1: the Save pressed while the conflict was read again sent nothing, and the text typed then
    was neither overwritten by the refill nor lost: it is sent by the next Save."""
    end = _at(reports, "last-save-during-reread")
    patches = [
        (r["json"]["display_name"], r["json"]["expected_version"])
        for r in end["requests"]
        if r["method"] == "PATCH"
    ]
    assert patches == [("Mine", 1), ("Typed while it was read again", 1)]


@needs_node
def test_a_conflict_elsewhere_leaves_the_profile_form_alone(reports: dict[str, Any]) -> None:
    """Last check N3: an itinerary's conflict reads the organisation again, but the profile form keeps what
    the person is typing in it."""
    end = _at(reports, "last-other-conflict")
    patches = [r["json"] for r in end["requests"] if r["method"] == "PATCH"]
    assert [p["display_name"] for p in patches] == ["Unsaved name"]


@needs_node
def test_a_refused_sign_in_while_a_conflict_is_read_again_signs_out(
    reports: dict[str, Any], catalogs: dict[str, Catalog]
) -> None:
    end = _at(reports, "last-reread-refused")
    assert end["signin_status"] == catalogs["en"].messages["signin.expired"]
    assert not end["visible"]["orgs"] and not end["visible"]["org"] and not end["org_title"]


@needs_node
def test_the_next_organisations_form_is_filled_even_with_the_focus_in_it(reports: dict[str, Any]) -> None:
    """Found in the final Chromium check: with the focus left in A's profile form, B's form came up empty, and
    a new name saved from it would have erased B's description and website. B's form is filled from B, and
    the save sends only what was changed, against B's version."""
    end = _at(reports, "final-switch-focus-in-form")
    patches = [(r["address"], r["json"]) for r in end["requests"] if r["method"] == "PATCH"]
    assert patches == [
        (
            f"/v1/portal/organisations/{OTHER}/profile",
            {"display_name": "Other, renamed", "expected_version": 7},
        )
    ]


@needs_node
def test_an_earlier_sign_ins_answer_about_the_same_organisation_is_dropped(reports: dict[str, Any]) -> None:
    """Closeout: the invariant behind the surviving mutants P2 and C-P2, stated directly. The administrator's
    answer about A, from a sign-in that has ended, arrives after a viewer opened A: the viewer's page keeps
    the viewer's role, and nothing more is asked (no member list or audit log with the viewer's token)."""
    viewer, end = (
        _at(reports, "closeout-same-org-next-sign-in", "viewer"),
        _at(reports, "closeout-same-org-next-sign-in"),
    )
    for state in (viewer, end):
        assert state["visible"]["org"] and "Viewer" in (state["org_role"] or "")
        assert not state["visible"]["members"] and state["members"] == [] and state["audit"] == []
        assert not state["visible"]["profile-form"] and not state["visible"]["link-form"]
    assert _since(end, viewer) == []


@needs_node
def test_a_late_catalogue_of_an_ended_sign_in_changes_nothing(reports: dict[str, Any]) -> None:
    end = _at(reports, "postfix-catalogue")
    assert end["visible"]["itinerary-form"] and {SPHINX, QAITBAY} <= {value for value, _ in end["picker"]}


@needs_node
def test_the_next_organisation_can_be_saved_while_the_last_ones_save_is_on_its_way(
    reports: dict[str, Any],
) -> None:
    tenant = reports["_pw"]["tenant"]
    both = _at(reports, "postfix-save-both", "both")
    patches = [
        (r["address"], r["json"]["expected_version"]) for r in both["requests"] if r["method"] == "PATCH"
    ]
    assert patches == [
        (f"/v1/portal/organisations/{tenant}/profile", 1),
        (f"/v1/portal/organisations/{OTHER}/profile", 7),
    ]
    end = _at(reports, "postfix-save-both")
    assert end["org_title"] == "Synthetic Other (fictional)" and _since(end, both) == []


# ----- static checks ---------------------------------------------------------------------------------------


def _asset(name: str) -> str:
    return (web_ui.STATIC_DIR / name).read_text(encoding="utf-8")


def test_the_portal_page_uses_no_storage_markup_or_other_origin() -> None:
    script = _asset("portal.js")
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
        "http://",
        "https://",
    ):
        assert forbidden not in script, forbidden
    page = _asset(web_ui.PORTAL_FILE)
    assert "<script>" not in page and "style=" not in page and "onclick" not in page.lower()
    assert re.findall(r'src="([^"]+)"', page) == ["/static/portal.js"]
    assert 'autocomplete="off"' in page and 'type="password"' in page


def test_every_key_the_portal_uses_exists_and_every_key_is_used(catalogs: dict[str, Catalog]) -> None:
    script = _asset("portal.js")
    page = _asset(web_ui.PORTAL_FILE)
    used = set(re.findall(r'\bt\(\s*"([a-z_]+\.[a-z0-9_.]+)"', script))
    used |= set(re.findall(r'"([a-z]+\.[a-z0-9_]+)"', script)) & set(catalogs["en"].messages)
    used |= set(re.findall(r'data-i18n="([^"]+)"', page))
    families = {"role.", "status.", "action.", "error."}
    source = catalogs["en"].messages
    assert used <= set(source), sorted(used - set(source))
    unused = sorted(key for key in source if key not in used and not any(key.startswith(f) for f in families))
    assert unused == [], unused
    for key, text in re.findall(r'data-i18n="([^"]+)"[^>]*>([^<]*)<', page):
        assert source[key] == text, key


def test_the_portal_catalogs_follow_the_catalog_rules(catalogs: dict[str, Catalog]) -> None:
    from eye_of_ra.domain.locales import check_catalogs  # noqa: PLC0415

    assert check_catalogs({Locale(code): catalog for code, catalog in catalogs.items()}) == []
    assert {code: catalog.review for code, catalog in catalogs.items()} == {
        "en": "source",
        "fr": "draft",
        "es": "draft",
        "ar": "draft",
    }
    assert catalogs["ar"].direction == "rtl"
    french = " ".join(str(value) for value in catalogs["fr"].messages.values())
    assert chr(0xA0) + ":" in french and " :" not in french


def test_the_tourist_page_loads_nothing_of_the_portal() -> None:
    page, script = _asset(web_ui.INDEX_FILE), _asset("app.js")
    assert "portal" not in page.lower() and "/v1/portal" not in script and "locales/portal" not in script


def _unused(_path: Path) -> None:  # pragma: no cover - keeps Path for type checkers
    return None


def test_the_partner_page_stays_small() -> None:
    """Uncompressed bytes the partner page loads before signing in (the HTML, the two stylesheets, the script
    and the English catalog): 122,934 bytes at T7. A provisional engineering budget of 128 KiB set at T7 to
    catch a regression, not an approved product budget (the partner page is development only)."""
    names = ("portal.html", "app.css", "portal.css", "portal.js")
    sizes = {name: len((web_ui.STATIC_DIR / name).read_bytes()) for name in names}
    sizes["locales/portal/en.json"] = len((web_ui.PORTAL_LOCALES_DIR / "en.json").read_bytes())
    assert sum(sizes.values()) < 128 * 1024, sizes
