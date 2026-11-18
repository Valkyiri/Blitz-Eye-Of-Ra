"""Guest guides, their QR codes and their figures over HTTP (tourism product T6, D-045 Proposed; D-Q45, D-Q42
and D-Q34 OPEN).

SYNTHETIC world (``tests/portal_world.py``, ``tests/guide_world.py``): fictional organisations A and B with an
administrator, an editor and a viewer each, an operator and an outsider; guides made of synthetic itineraries
and branded links; synthetic figures. The cases follow the T6 brief: public and private kept apart (a guest
sees one guide's public view and nothing else; a draft, a changed or a withdrawn guide shows nothing), only an
administrator approves and nothing is published, codes that cannot be guessed and say nothing, QR codes that
read back as the local address only, counting only with consent, once per event key, as numbers only, figures
suppressed below 10 and never crossing organisations, and retention."""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eye_of_ra.domain.guest_guides import GuestEvent
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import api as api_module
from eye_of_ra.interfaces.api import create_app
from eye_of_ra.interfaces.guest_api import GuestLimiter
from tests.api_world import build_world
from tests.guide_world import (
    HATSHEPSUT,
    QAITBAY,
    SPHINX,
    MadeGuide,
    approve,
    event,
    itinerary,
    link,
    made_guide,
    new_key,
    org,
    rows,
    seed_counts,
    withdraw,
)
from tests.portal_world import PortalWorld, build_portal_world
from tests.qr_reader import read

pytestmark = pytest.mark.integration

GENERIC_404 = {"code": "not_found", "detail": "There is nothing at this address.", "errors": []}
UNAVAILABLE = {
    "code": "guide_unavailable",
    "detail": "This guide is not available at the moment.",
    "errors": [],
}
GUIDE_URL = re.compile(r"http://127\.0\.0\.1:8000/guide\?x=[a-z2-7]{26}")


@pytest.fixture(scope="module")
def pw(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> PortalWorld:
    return build_portal_world(tmp_path_factory.mktemp("guest-api"), registry)


@pytest.fixture
def fresh(tmp_path: Path, registry: LandmarkRegistry) -> PortalWorld:
    return build_portal_world(tmp_path, registry)


def _plain(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key != "request_id"}


def _guest(pw: PortalWorld, code: str) -> Any:
    return pw.client.get(f"/v1/guest/guides/{code}")


def _today() -> str:
    from datetime import UTC, datetime  # noqa: PLC0415 - only the figure tests need the real day

    return datetime.now(UTC).strftime("%Y-%m-%d")


def _days_after(day: str, days: int) -> str:
    from datetime import date, timedelta  # noqa: PLC0415

    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def _guide_state(pw: PortalWorld, guide: MadeGuide) -> dict[str, Any]:
    listed = pw.client.get(org(guide.tenant, "/guides"), headers=pw.headers(guide.tenant.viewer)).json()
    return next(item for item in listed if item["link_id"] == guide.link_id)


# ----- what a guest sees ---------------------------------------------------------------------------------


def test_guest_routes_answer_404_while_the_portal_is_off(tmp_path: Path, registry: LandmarkRegistry) -> None:
    off = build_world(tmp_path, registry)
    code = "a" * 26
    for response in (
        off.client.get(f"/v1/guest/guides/{code}"),
        off.client.post(
            f"/v1/guest/guides/{code}/events",
            json={"event": "opened", "key": new_key(), "consent": "granted"},
        ),
    ):
        assert response.status_code == 404 and _plain(response.json()) == GENERIC_404


def test_an_approved_guide_opens_without_any_credential(pw: PortalWorld) -> None:
    guide = made_guide(pw, pw.a, (QAITBAY, SPHINX))
    assert GUIDE_URL.fullmatch(guide.url)
    response = _guest(pw, guide.code)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "partner_name": "Synthetic Tours A (fictional)",
        "label": "Synthetic guide",
        "title": "Synthetic guide route",
        "note": "Synthetic business note",
        "content_kind": "business_written",
        "stops": [QAITBAY, SPHINX],  # the organisation's order
        "status": "preview",
        "development_preview": True,
        "counting": {
            "consent": "required",
            "events": ["opened", "landmark_viewed"],
            "kept_days": 90,
            "shown_from": 10,
            "stored": ["day", "event", "place", "origin", "count"],
        },
    }
    # nothing that identifies the organisation, the link, a member or the store reaches a guest
    for secret in (
        pw.a.tenant_id,
        guide.link_id,
        guide.itinerary_id,
        pw.a.admin.user_id,
        pw.a.editor.user_id,
    ):
        assert secret not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    assert rows(pw) == [] or all(row[1] != guide.link_id for row in rows(pw))  # reading counts nothing


def test_unknown_and_malformed_codes_answer_alike(pw: PortalWorld) -> None:
    real = made_guide(pw, pw.a)
    probes = [
        "".join(
            secrets.choice("abcdefghijklmnopqrstuvwxyz234567") for _ in range(26)
        ),  # well formed, unknown
        real.code.upper(),
        real.code[:-1],
        real.code + "a",
        real.code[:-1] + "1",  # outside the alphabet
        "%27%20OR%201%3D1--",
        "..%2f..%2fportal",
        pw.a.tenant_id,
        real.link_id,
        "%E2%80%AE" + real.code[1:],
    ]
    for probe in probes:
        response = _guest(pw, probe)
        assert response.status_code == 404 and _plain(response.json()) == GENERIC_404, probe
        posted = pw.client.post(
            f"/v1/guest/guides/{probe}/events",
            json={"event": "opened", "key": new_key(), "consent": "granted"},
        )
        assert posted.status_code == 404 and _plain(posted.json()) == GENERIC_404, probe
    assert _guest(pw, real.code).status_code == 200


def test_a_link_is_a_draft_until_an_administrator_approves_it(pw: PortalWorld) -> None:
    route = itinerary(pw, pw.a)
    made = link(pw, pw.a, route["itinerary_id"])
    listed = pw.client.get(org(pw.a, "/guides"), headers=pw.headers(pw.a.viewer)).json()
    draft = next(item for item in listed if item["link_id"] == made["link_id"])
    assert draft == {
        "link_id": made["link_id"],
        "status": "draft",
        "guest_url": None,
        "approved_at": None,
        "approved_by": None,
        "approved_link_version": None,
        "approved_itinerary_version": None,
        "version": 0,
        "publication": "not_available",
    }
    assert all(row[1] != made["link_id"] for row in rows(pw, "guides"))  # no code exists for a draft


def test_an_edit_takes_the_guide_out_of_the_preview_until_approved_again(fresh: PortalWorld) -> None:
    pw = fresh
    guide = made_guide(pw, pw.a)
    assert _guest(pw, guide.code).status_code == 200
    # the editor changes the itinerary: guests see nothing until an administrator approves again
    changed = pw.client.put(
        org(pw.a, f"/itineraries/{guide.itinerary_id}"),
        headers=pw.headers(pw.a.editor),
        json={
            "title": "Edited by the editor",
            "stops": [SPHINX],
            "expected_version": guide.itinerary_version,
        },
    )
    assert changed.status_code == 200
    response = _guest(pw, guide.code)
    assert response.status_code == 410 and _plain(response.json()) == UNAVAILABLE
    assert "Edited by the editor" not in response.text
    assert _guide_state(pw, guide)["status"] == "changed"
    # approved again, at the new itinerary version: the same code opens the edited guide
    again = approve(pw, pw.a, guide.link_id, guide.link_version, changed.json()["version"])
    assert again.status_code == 200 and again.json()["guest_url"] == guide.url
    assert _guest(pw, guide.code).json()["title"] == "Edited by the editor"
    # the editor changes the link itself: out of the preview again
    relabelled = pw.client.put(
        org(pw.a, f"/links/{guide.link_id}"),
        headers=pw.headers(pw.a.editor),
        json={
            "slug": "relabelled",
            "label": "Relabelled",
            "itinerary_id": guide.itinerary_id,
            "expected_version": 1,
        },
    )
    assert relabelled.status_code == 200
    assert _guest(pw, guide.code).status_code == 410
    # moving the link to another itinerary is a change too
    other = itinerary(pw, pw.a, (HATSHEPSUT,))
    moved = pw.client.put(
        org(pw.a, f"/links/{guide.link_id}"),
        headers=pw.headers(pw.a.editor),
        json={
            "slug": "relabelled",
            "label": "Relabelled",
            "itinerary_id": other["itinerary_id"],
            "expected_version": 2,
        },
    )
    assert moved.status_code == 200 and _guest(pw, guide.code).status_code == 410
    approved = approve(pw, pw.a, guide.link_id, 3, other["version"])
    assert approved.status_code == 200
    assert _guest(pw, guide.code).json()["stops"] == [HATSHEPSUT]


def test_withdrawal_and_suspension_show_guests_nothing_at_once(fresh: PortalWorld) -> None:
    pw = fresh
    guide = made_guide(pw, pw.a)
    assert withdraw(pw, pw.a, guide.link_id).json()["status"] == "disabled"
    assert _guest(pw, guide.code).status_code == 410
    assert event(pw, guide.code).status_code == 410
    assert rows(pw) == []
    # approved again with the same code (a printed QR code keeps working once the guide is approved again)
    assert approve(pw, pw.a, guide.link_id, guide.link_version, guide.itinerary_version).status_code == 200
    assert _guest(pw, guide.code).status_code == 200
    # the platform suspends the organisation: its guides are unavailable to guests at once
    suspend = pw.client.put(
        f"/v1/portal/operator/organisations/{pw.a.tenant_id}/status",
        headers=pw.headers(pw.operator),
        json={"status": "suspended"},
    )
    assert suspend.status_code == 204
    response = _guest(pw, guide.code)
    assert response.status_code == 410 and _plain(response.json()) == UNAVAILABLE  # never "suspended"
    assert event(pw, guide.code).status_code == 410 and rows(pw) == []
    pw.client.put(
        f"/v1/portal/operator/organisations/{pw.a.tenant_id}/status",
        headers=pw.headers(pw.operator),
        json={"status": "active"},
    )
    assert _guest(pw, guide.code).status_code == 200


def test_deleting_the_itinerary_or_the_link_ends_the_guide(fresh: PortalWorld) -> None:
    pw = fresh
    guide = made_guide(pw, pw.a)
    assert event(pw, guide.code).status_code == 204 and len(rows(pw)) == 1
    deleted = pw.client.delete(
        org(pw.a, f"/itineraries/{guide.itinerary_id}"), headers=pw.headers(pw.a.editor)
    )
    assert deleted.status_code == 204
    assert _guest(pw, guide.code).status_code == 410
    assert _guide_state(pw, guide)["status"] == "changed"
    # an editor cannot delete a link whose guide was approved: that would end its code and delete its
    # figures, an administrator's decision (T6 review F3); nothing changes
    refused = pw.client.delete(org(pw.a, f"/links/{guide.link_id}"), headers=pw.headers(pw.a.editor))
    assert refused.status_code == 409 and refused.json()["errors"][0]["type"] == "conflict_guide_exists"
    assert len(rows(pw, "guides")) == 1 and len(rows(pw)) == 1
    # an administrator's deletion deletes the guide and its figures: the code is unknown from then on, never
    # reused, and the audit log records that a guide went with the link
    gone = pw.client.delete(org(pw.a, f"/links/{guide.link_id}"), headers=pw.headers(pw.a.admin))
    assert gone.status_code == 204
    assert _guest(pw, guide.code).status_code == 404
    assert rows(pw, "guides") == [] and rows(pw) == []
    latest = pw.client.get(org(pw.a, "/audit"), headers=pw.headers(pw.a.admin)).json()[0]
    assert (latest["action"], latest["object_id"], latest["fields"]) == (
        "link.deleted",
        guide.link_id,
        ["guide_status"],
    )
    # a link that never had a guide is deleted by an editor as before (T5), and recorded without the field
    plain = link(pw, pw.a, None)
    assert (
        pw.client.delete(org(pw.a, f"/links/{plain['link_id']}"), headers=pw.headers(pw.a.editor)).status_code
        == 204
    )
    latest = pw.client.get(org(pw.a, "/audit"), headers=pw.headers(pw.a.admin)).json()[0]
    assert (latest["object_id"], latest["fields"]) == (plain["link_id"], [])


# ----- who decides what guests see ------------------------------------------------------------------------


def test_only_an_administrator_approves_and_only_in_their_organisation(pw: PortalWorld) -> None:
    route = itinerary(pw, pw.a)
    made = link(pw, pw.a, route["itinerary_id"])
    body = {"status": "preview", "link_version": made["version"], "itinerary_version": route["version"]}
    path = org(pw.a, f"/links/{made['link_id']}/guide")
    for user in (pw.a.editor, pw.a.viewer):
        response = pw.client.put(path, headers=pw.headers(user), json=body)
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
    for user in (pw.b.admin, pw.b.editor, pw.outsider, pw.operator):
        response = pw.client.put(path, headers=pw.headers(user), json=body)
        assert response.status_code == 404 and _plain(response.json()) == GENERIC_404
    # forged: B's administrator names A's link under B's own organisation, and A's link with B's tenant id
    forged = pw.client.put(
        org(pw.b, f"/links/{made['link_id']}/guide"), headers=pw.headers(pw.b.admin), json=body
    )
    assert forged.status_code == 404 and _plain(forged.json()) == GENERIC_404
    theirs = link(pw, pw.b, itinerary(pw, pw.b)["itinerary_id"])
    across = pw.client.put(
        org(pw.a, f"/links/{theirs['link_id']}/guide"),
        headers=pw.headers(pw.a.admin),
        json={"status": "preview", "link_version": 1, "itinerary_version": 1},
    )
    assert across.status_code == 404 and _plain(across.json()) == GENERIC_404
    assert _guide_state_of(pw, made["link_id"])["status"] == "draft"
    # no token at all
    assert pw.client.put(path, json=body).status_code == 401


def _guide_state_of(pw: PortalWorld, link_id: str) -> dict[str, Any]:
    listed = pw.client.get(org(pw.a, "/guides"), headers=pw.headers(pw.a.admin)).json()
    return next(item for item in listed if item["link_id"] == link_id)


def test_an_approval_names_what_was_approved(pw: PortalWorld) -> None:
    route = itinerary(pw, pw.a)
    made = link(pw, pw.a, route["itinerary_id"])
    path = org(pw.a, f"/links/{made['link_id']}/guide")
    admin = pw.headers(pw.a.admin)

    def kind(response: Any) -> str:
        return str(response.json()["errors"][0]["type"])

    stale_link = pw.client.put(
        path,
        headers=admin,
        json={"status": "preview", "link_version": 9, "itinerary_version": route["version"]},
    )
    assert stale_link.status_code == 409 and kind(stale_link) == "conflict_edited_since"
    stale_route = pw.client.put(
        path,
        headers=admin,
        json={"status": "preview", "link_version": made["version"], "itinerary_version": 9},
    )
    assert stale_route.status_code == 409 and kind(stale_route) == "conflict_edited_since"
    withdraw_first = pw.client.put(path, headers=admin, json={"status": "disabled"})
    assert withdraw_first.status_code == 409 and kind(withdraw_first) == "conflict_not_approved"
    bare = link(pw, pw.a, None)
    no_route = pw.client.put(
        org(pw.a, f"/links/{bare['link_id']}/guide"),
        headers=admin,
        json={"status": "preview", "link_version": bare["version"], "itinerary_version": 1},
    )
    assert no_route.status_code == 409 and kind(no_route) == "conflict_no_itinerary"
    for wrong in (
        {"status": "preview"},  # versions missing
        {"status": "preview", "link_version": 0, "itinerary_version": 1},
        {"status": "published", "link_version": 1, "itinerary_version": 1},
        {"status": "public", "link_version": 1, "itinerary_version": 1},
        {"status": "draft"},
        {"status": "changed"},
        {"status": ""},
        {"status": "preview", "link_version": 1, "itinerary_version": 1, "tenant_id": pw.b.tenant_id},
        {"status": "preview", "link_version": 1, "itinerary_version": 1, "public": True},
        {"status": "preview", "link_version": 2**31, "itinerary_version": 1},
    ):
        response = pw.client.put(path, headers=admin, json=wrong)
        assert response.status_code == 422 and response.json()["code"] == "invalid_request", wrong
    assert _guide_state_of(pw, made["link_id"])["status"] == "draft"


def test_every_decision_is_audited_in_its_own_organisation_only(fresh: PortalWorld) -> None:
    pw = fresh
    before_b = rows(pw, "audit_log")
    guide = made_guide(pw, pw.a)
    withdraw(pw, pw.a, guide.link_id)
    records = pw.client.get(org(pw.a, "/audit"), headers=pw.headers(pw.a.admin)).json()
    decisions = [r for r in records if r["action"].startswith("guide.")]
    assert [
        (r["action"], r["object_type"], r["object_id"], r["fields"], r["actor_user_id"]) for r in decisions
    ] == [
        ("guide.withdrawn", "link", guide.link_id, ["guide_status"], pw.a.admin.user_id),
        ("guide.preview_approved", "link", guide.link_id, ["guide_status"], pw.a.admin.user_id),
    ]
    assert guide.code not in json.dumps(records)  # the audit log never holds the code
    b_records = [r for r in rows(pw, "audit_log") if r[1] == pw.b.tenant_id]
    assert b_records == [r for r in before_b if r[1] == pw.b.tenant_id]
    # counting is not a change to business content: nothing is audited for it
    count_before = len(rows(pw, "audit_log"))
    assert event(pw, guide.code).status_code == 410  # withdrawn
    assert len(rows(pw, "audit_log")) == count_before


def test_nothing_is_published_and_no_address_names_another_machine(pw: PortalWorld) -> None:
    document = pw.client.get("/v1/openapi.json").json()
    paths = " ".join(document["paths"])
    assert "publish" not in paths and "public" not in paths
    guide = made_guide(pw, pw.a)
    state = _guide_state(pw, guide)
    assert state["publication"] == "not_available" and GUIDE_URL.fullmatch(state["guest_url"])
    # a guide's status takes only the two values an administrator may set
    schema = document["components"]["schemas"]["GuideIn"]["properties"]["status"]
    assert "`preview`" in schema["description"] and "`disabled`" in schema["description"]


# ----- QR codes -------------------------------------------------------------------------------------------


def test_the_qr_code_reads_back_as_the_local_address_and_nothing_else(pw: PortalWorld) -> None:
    guide = made_guide(pw, pw.a)
    for user in (pw.a.admin, pw.a.editor, pw.a.viewer):
        response = pw.client.get(org(pw.a, f"/links/{guide.link_id}/qr"), headers=pw.headers(user))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["url"] == guide.url and GUIDE_URL.fullmatch(body["url"])
        assert read(body["modules"]) == guide.url  # read back by a reader apart from the encoder
        assert body["error_correction"] == "M" and body["quiet_zone"] == 4
        assert body["size"] == 17 + 4 * body["version"] == len(body["modules"])
        token = pw.token(user)
        for secret in (pw.a.tenant_id, guide.link_id, guide.itinerary_id, user.user_id, token):
            assert secret not in read(body["modules"])
    # the same code every time: deterministic
    first = pw.client.get(org(pw.a, f"/links/{guide.link_id}/qr"), headers=pw.headers(pw.a.admin)).json()
    second = pw.client.get(org(pw.a, f"/links/{guide.link_id}/qr"), headers=pw.headers(pw.a.viewer)).json()
    assert first == second


def test_a_qr_code_exists_only_for_a_guide_guests_can_open(fresh: PortalWorld) -> None:
    pw = fresh
    route = itinerary(pw, pw.a)
    draft = link(pw, pw.a, route["itinerary_id"])
    response = pw.client.get(org(pw.a, f"/links/{draft['link_id']}/qr"), headers=pw.headers(pw.a.admin))
    assert response.status_code == 409 and response.json()["errors"][0]["type"] == "conflict_not_in_preview"
    guide = made_guide(pw, pw.a)
    withdraw(pw, pw.a, guide.link_id)
    disabled = pw.client.get(org(pw.a, f"/links/{guide.link_id}/qr"), headers=pw.headers(pw.a.admin))
    assert disabled.status_code == 409 and guide.code not in disabled.text
    for user in (pw.b.admin, pw.outsider, pw.operator):
        foreign = pw.client.get(org(pw.a, f"/links/{guide.link_id}/qr"), headers=pw.headers(user))
        assert foreign.status_code == 404 and _plain(foreign.json()) == GENERIC_404
    across = pw.client.get(org(pw.b, f"/links/{guide.link_id}/qr"), headers=pw.headers(pw.b.admin))
    assert across.status_code == 404


@pytest.mark.parametrize(
    "origin",
    [
        "http://example.com:8000",
        "https://127.0.0.1:8000",
        "http://127.0.0.1",  # no port
        "http://127.0.0.1:8000/path",
        "http://127.0.0.1:8000/?x=1",
        "http://user@127.0.0.1:8000",
        "http://127.0.0.2:8000",
        "http://0.0.0.0:8000",
        "http://localhost.example:8000",
        "javascript:alert(1)",
        "//127.0.0.1:8000",
    ],
)
def test_a_guide_origin_that_is_not_this_machine_is_refused(pw: PortalWorld, origin: str) -> None:
    with pytest.raises(ValueError, match="guide origin"):
        create_app(lambda: pw.api.pipeline, pw.api.settings, guest_origin=origin)


def test_the_guide_origin_follows_the_served_loopback_address(pw: PortalWorld) -> None:
    for origin, expected in (
        ("http://[::1]:9000", "http://[::1]:9000"),
        ("http://localhost:8123/", "http://localhost:8123"),
    ):
        client = TestClient(create_app(lambda: pw.api.pipeline, pw.api.settings, guest_origin=origin))
        guide = made_guide(pw, pw.a)
        listed = client.get(org(pw.a, "/guides"), headers=pw.headers(pw.a.admin)).json()
        url = next(item for item in listed if item["link_id"] == guide.link_id)["guest_url"]
        assert url == f"{expected}/guide?x={guide.code}"


# ----- counting ----------------------------------------------------------------------------------------


def test_an_event_is_counted_once_and_kept_as_a_number_only(fresh: PortalWorld) -> None:
    pw = fresh
    guide = made_guide(pw, pw.a)
    key = new_key()
    body = {"event": "opened", "landmark_id": None, "key": key, "consent": "granted"}
    for _ in range(3):  # the same event sent again, or replayed: counted once
        response = pw.client.post(f"/v1/guest/guides/{guide.code}/events", json=body)
        assert response.status_code == 204 and response.content == b""
    assert event(pw, guide.code).status_code == 204  # another opening, with its own key
    assert event(pw, guide.code, "landmark_viewed", SPHINX).status_code == 204
    today = _today()
    until = _days_after(today, 89)  # kept 90 days, today included: the last day is fixed when written
    assert rows(pw) == [
        (pw.a.tenant_id, guide.link_id, today, "landmark_viewed", SPHINX, "local_preview", 1, until),
        (pw.a.tenant_id, guide.link_id, today, "opened", "", "local_preview", 2, until),
    ]
    # all that is kept: no address, agent, device, session, user, cookie, location, question or time of day
    connection = sqlite3.connect(pw.store.path)
    try:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(guest_counts)")]
    finally:
        connection.close()
    assert columns == ["tenant_id", "link_id", "day", "event", "landmark_id", "source", "count", "keep_until"]
    assert "set-cookie" not in pw.client.post(f"/v1/guest/guides/{guide.code}/events", json=body).headers


def test_events_that_break_a_rule_are_refused_and_count_nothing(fresh: PortalWorld) -> None:
    pw = fresh
    guide = made_guide(pw, pw.a, (SPHINX,))
    path = f"/v1/guest/guides/{guide.code}/events"
    good = {"event": "opened", "landmark_id": None, "key": new_key(), "consent": "granted"}
    for wrong in (
        {**good, "consent": "denied"},
        {**good, "consent": ""},
        {key: value for key, value in good.items() if key != "consent"},
        {**good, "event": "purchased"},
        {**good, "event": "opened", "landmark_id": SPHINX},  # an opening names no place
        {**good, "event": "landmark_viewed", "landmark_id": QAITBAY},  # not a place of this guide
        {**good, "event": "landmark_viewed", "landmark_id": "lm_not_in_the_catalogue"},
        {**good, "event": "landmark_viewed", "landmark_id": "<img src=x>"},
        {**good, "event": "landmark_viewed", "landmark_id": None},
        {**good, "key": "short"},
        {**good, "key": "x" * 22 + "!"},
        {**good, "key": "a/b+c=" * 4},
        {**good, "device_id": "synthetic"},
        {**good, "latitude": 29.9},
        {**good, "question": "synthetic"},
    ):
        response = pw.client.post(path, json=wrong)
        assert response.status_code == 422 and response.json()["code"] == "invalid_request", wrong
    too_big = pw.client.post(
        path,
        content=b'{"event": "opened", "pad": "' + b"x" * 1100 + b'"}',
        headers={"Content-Type": "application/json"},
    )
    assert too_big.status_code == 413 and too_big.json()["code"] == "request_too_large"
    assert rows(pw) == []


def test_events_from_another_site_are_refused(pw: PortalWorld) -> None:
    guide = made_guide(pw, pw.a)
    guarded = TestClient(
        create_app(lambda: pw.api.pipeline, pw.api.settings, allowed_hosts=("127.0.0.1",)),
        base_url="http://127.0.0.1",
    )
    path = f"/v1/guest/guides/{guide.code}/events"
    before = rows(pw)
    for headers in (
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Origin": "http://127.0.0.1:9999"},
    ):
        response = guarded.post(
            path, headers=headers, json={"event": "opened", "key": new_key(), "consent": "granted"}
        )
        assert response.status_code == 403 and response.json()["code"] == "cross_site_request", headers
    assert rows(pw) == before
    same = guarded.post(
        path,
        headers={"Origin": "http://127.0.0.1", "Sec-Fetch-Site": "same-origin"},
        json={"event": "opened", "key": new_key(), "consent": "granted"},
    )
    assert same.status_code == 204
    # a page of another host name that resolves here (DNS rebinding) is refused before anything is read
    rebound = guarded.get(f"/v1/guest/guides/{guide.code}", headers={"Host": "evil.example"})
    assert rebound.status_code == 400 and rebound.json()["code"] == "invalid_host"


class _Clock:
    """A clock the test moves by hand: no window ends inside a test unless the test moves the clock there."""

    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_the_guest_limiter_counts_per_guide_and_per_organisation_per_window_of_its_clock() -> None:
    clock = _Clock(119.0)
    limiter = GuestLimiter(2, 3, clock=clock)
    assert [limiter.admit("guide-a", "org-1") for _ in range(3)] == [None, None, 1]
    assert limiter.admit("guide-b", "org-1") is None  # the organisation's third event of the window
    assert limiter.admit("guide-c", "org-1") == 1  # all its guides together are over their limit
    # another organisation's limit is its own (T6 final review F2): org-1's events change nothing for it
    assert [limiter.admit("guide-d", "org-2") for _ in range(3)] == [None, None, 1]
    assert limiter.admit("guide-e", "org-2") is None
    clock.now = 120.0  # a new window starts empty: nothing of the last one is kept
    assert limiter.admit("guide-a", "org-1") is None and limiter.admit("guide-c", "org-1") is None
    clock.now = 179.5
    assert [limiter.admit("guide-a", "org-1") for _ in range(2)] == [None, 1]


def test_one_organisations_events_never_decide_whether_anothers_are_counted(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T6 final review F2: with one limit for all guides of every organisation, A could fill it and learn from
    its own figures how many events B's guides received that minute, or keep them from being counted. Each
    organisation now has its own limit of all its guides."""
    clock = _Clock(600.0)
    real = GuestLimiter
    monkeypatch.setattr(api_module, "GuestLimiter", lambda per, total: real(per, total, clock=clock))
    pw = build_portal_world(tmp_path, registry, guest_events_per_minute=2)  # 2 per guide, 20 per organisation
    a_guides = [made_guide(pw, pw.a) for _ in range(11)]
    b_guide = made_guide(pw, pw.b)
    for guide in a_guides[:10]:  # A uses up its organisation's 20 events of this minute
        assert [event(pw, guide.code).status_code for _ in range(2)] == [204, 204]
    assert event(pw, a_guides[10].code).status_code == 204  # A's eleventh guide: over A's limit
    assert event(pw, b_guide.code).status_code == 204  # B's guide: B's own limit, untouched by A

    def counted(made: MadeGuide) -> int:
        return sum(row[6] for row in rows(pw) if row[1] == made.link_id)

    assert [counted(guide) for guide in a_guides] == [2] * 10 + [0]
    assert counted(b_guide) == 1


def test_guest_events_are_limited_per_guide_and_minute(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = _Clock(600.0)
    real = GuestLimiter
    monkeypatch.setattr(api_module, "GuestLimiter", lambda per, total: real(per, total, clock=clock))
    pw = build_portal_world(tmp_path, registry, guest_events_per_minute=3)
    guide = made_guide(pw, pw.a)
    other = made_guide(pw, pw.a)

    def counted(made: MadeGuide) -> int:
        return sum(row[6] for row in rows(pw) if row[1] == made.link_id)

    # beyond the limit an event is not counted, and the answer is the same 204: it tells no sender how many
    # events arrived this minute (T6 post-fix finding 1)
    answers = [event(pw, guide.code) for _ in range(5)]
    assert [answer.status_code for answer in answers] == [204] * 5
    assert {answer.content for answer in answers} == {b""} and all(
        "retry-after" not in a.headers for a in answers
    )
    assert counted(guide) == 3
    clock.now = 659.0
    assert event(pw, guide.code).status_code == 204 and counted(guide) == 3
    assert event(pw, other.code).status_code == 204 and counted(other) == 1  # another guide has its own limit
    clock.now = 660.0
    assert event(pw, guide.code).status_code == 204 and counted(guide) == 4


# ----- figures --------------------------------------------------------------------------------------------


def test_figures_are_suppressed_below_ten_and_stay_in_their_organisation(fresh: PortalWorld) -> None:
    pw = fresh
    today = _today()
    yesterday = _days_after(today, -1)
    a_guide = made_guide(pw, pw.a)
    b_guide = made_guide(pw, pw.b)
    seed_counts(
        pw,
        a_guide,
        [
            (yesterday, GuestEvent.OPENED, None, 12),
            (yesterday, GuestEvent.LANDMARK_VIEWED, SPHINX, 9),  # below 10: never shown
            (yesterday, GuestEvent.LANDMARK_VIEWED, QAITBAY, 10),
            (today, GuestEvent.OPENED, None, 500),  # today has not ended: in no report yet
        ],
        today,
    )
    seed_counts(pw, b_guide, [(yesterday, GuestEvent.OPENED, None, 5000)], today)
    for _ in range(3):  # three local preview openings of A's guide today: never in today's report
        assert event(pw, a_guide.code).status_code == 204
    for user in (pw.a.admin, pw.a.editor):
        response = pw.client.get(org(pw.a, "/analytics"), headers=pw.headers(user))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["figures"] == [
            {
                "day": yesterday,
                "link_id": a_guide.link_id,
                "event": "landmark_viewed",
                "landmark_id": QAITBAY,
                "source": "synthetic",
                "count": 10,
            },
            {
                "day": yesterday,
                "link_id": a_guide.link_id,
                "event": "opened",
                "landmark_id": None,
                "source": "synthetic",
                "count": 12,
            },
        ]
        assert body["shown_openings"] == 12 and body["guides_with_shown_openings"] == 1  # 3 + 9 not in it
        assert body["shown_from"] == 10 and body["complete"] is True
        assert body["kind"] == "synthetic_and_local_preview" and body["kept_days"] == 90
        assert b_guide.link_id not in response.text and "5000" not in response.text
        assert body["last_day"] == yesterday and all(item["day"] != today for item in body["figures"])
    b_view = pw.client.get(org(pw.b, "/analytics"), headers=pw.headers(pw.b.admin)).json()
    assert [item["count"] for item in b_view["figures"]] == [5000] and a_guide.link_id not in json.dumps(
        b_view
    )
    viewer = pw.client.get(org(pw.a, "/analytics"), headers=pw.headers(pw.a.viewer))
    assert viewer.status_code == 403 and viewer.json()["code"] == "forbidden"
    for user in (pw.b.admin, pw.b.editor, pw.outsider, pw.operator):
        response = pw.client.get(org(pw.a, "/analytics"), headers=pw.headers(user))
        assert response.status_code == 404 and _plain(response.json()) == GENERIC_404
    # the operator has no figures route at all, and no organisation's figures reach the operator's view
    document = pw.client.get("/v1/openapi.json").json()
    assert not any("operator" in path and "analytics" in path for path in document["paths"])


def test_a_figure_below_ten_is_told_from_none_by_nothing(fresh: PortalWorld) -> None:
    pw = fresh
    today = _today()
    once = made_guide(pw, pw.a)
    never = made_guide(pw, pw.a)
    seed_counts(pw, once, [(_days_after(today, -1), GuestEvent.OPENED, None, 1)], today)
    body = pw.client.get(org(pw.a, "/analytics"), headers=pw.headers(pw.a.admin)).json()
    assert body["figures"] == [] and body["shown_openings"] == 0 and body["guides_with_shown_openings"] == 0
    assert once.link_id not in json.dumps(body) and never.link_id not in json.dumps(body)


@pytest.mark.parametrize(
    "query",
    [
        "from=2026-02-30&to=2026-03-01",
        "from=2026-1-01&to=2026-01-02",
        "from=yesterday&to=today",
        "from=2026-01-01",  # one bound only
        "to=2026-01-01",
        "from=2099-01-01&to=2099-01-02",  # the future
        "from=2000-01-01&to=2000-01-02",  # older than figures are kept
        "from=%27%20OR%201%3D1&to=2026-01-01",
        "from=2026-01-01T00:00&to=2026-01-02",
        "from=%D9%A2%D9%A0%D9%A2%D9%A6-11-01&to=2026-11-02",  # Arabic-Indic digits (review I6)
    ],
)
def test_figure_periods_are_checked(pw: PortalWorld, query: str) -> None:
    response = pw.client.get(org(pw.a, f"/analytics?{query}"), headers=pw.headers(pw.a.admin))
    assert response.status_code == 422 and response.json()["code"] == "invalid_request", query
    assert "OR 1=1" not in response.text


def test_figure_period_order_length_and_default(pw: PortalWorld) -> None:
    from datetime import date, timedelta  # noqa: PLC0415

    today = date.fromisoformat(_today())
    admin = pw.headers(pw.a.admin)
    backwards = pw.client.get(
        org(pw.a, f"/analytics?from={today}&to={today - timedelta(days=1)}"), headers=admin
    )
    assert backwards.status_code == 422
    yesterday = today - timedelta(days=1)
    kept = pw.client.get(
        org(pw.a, f"/analytics?from={today - timedelta(days=89)}&to={yesterday}"), headers=admin
    )
    assert kept.status_code == 200  # 89 ended days, all kept and within the 92-day bound
    # the current day is never reported: reading again and again would tell when events arrive (review F1)
    for to in (today, today + timedelta(days=1)):
        current = pw.client.get(org(pw.a, f"/analytics?from={yesterday}&to={to}"), headers=admin)
        assert current.status_code == 422 and current.json()["errors"][0]["location"] == "body.to"
    default = pw.client.get(org(pw.a, "/analytics"), headers=admin).json()
    assert default["last_day"] == str(yesterday) and default["first_day"] == str(
        yesterday - timedelta(days=27)
    )


def test_refused_events_use_up_no_limit(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T6 review F4: the per-minute limits count valid events of guides guests may open only. Events refused
    for their content, events for unknown codes or for unavailable guides, and replays, use up nothing."""
    clock = _Clock(600.0)
    real = GuestLimiter
    monkeypatch.setattr(api_module, "GuestLimiter", lambda per, total: real(per, total, clock=clock))
    pw = build_portal_world(tmp_path, registry, guest_events_per_minute=2)  # 2 per guide, 20 per organisation
    guide = made_guide(pw, pw.a)
    withdrawn = made_guide(pw, pw.a)
    withdraw(pw, pw.a, withdrawn.link_id)
    key = new_key()
    assert event(pw, guide.code, key=key).status_code == 204  # one counted
    for _ in range(30):
        assert event(pw, guide.code, consent="no").status_code == 422
        assert event(pw, "b" * 26).status_code == 404
        assert event(pw, withdrawn.code).status_code == 410
        assert event(pw, guide.code, key=key).status_code == 204  # a replay: not counted, not charged
        # a place that is not one of the guide's, and an opening with a place (post-fix finding 2)
        assert event(pw, guide.code, "landmark_viewed", HATSHEPSUT).status_code == 422
        assert event(pw, guide.code, "opened", SPHINX).status_code == 422
    assert event(pw, guide.code).status_code == 204  # the second counted event of this guide
    assert sum(row[6] for row in rows(pw) if row[1] == guide.link_id) == 2
    assert event(pw, guide.code).status_code == 204  # over the limit: the same answer, not counted
    assert sum(row[6] for row in rows(pw) if row[1] == guide.link_id) == 2
