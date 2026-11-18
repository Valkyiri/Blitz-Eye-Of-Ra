"""Tenant isolation of the partner portal, per endpoint and role (tourism product T5, PRODUCT_SPEC.md
criterion "Tenant isolation: no cross-tenant read or write on any endpoint, tested per endpoint and role").

SYNTHETIC world (``tests/portal_world.py``): fictional organisations A and B, each with an administrator, an
editor and a viewer; a platform operator; an outsider. Every case targets tenant A. Members of A get what
their role allows (else 403); everyone else (B's people, the outsider, the operator) gets the same 404 as an
address that does not exist, and nothing changes. Adversarial cases follow: forged and foreign identifiers,
enumeration through errors, role escalation, suspensions, token replay, cross-site requests, limits, the audit
log's completeness and the separation of business content from the evidence and the answers."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.tenancy import Role, User
from eye_of_ra.interfaces import api as api_module
from eye_of_ra.interfaces.api import create_app
from eye_of_ra.interfaces.portal_api import PortalLimiter
from tests import fakes
from tests.api_world import build_world, image_part
from tests.guide_world import itinerary as guide_itinerary
from tests.guide_world import link as guide_link
from tests.guide_world import made_guide
from tests.portal_world import SECRET, PortalWorld, Tenant, build_portal_world

pytestmark = pytest.mark.integration

SPHINX = "lm_great_sphinx"
QAITBAY = "lm_qaitbay_citadel"
GENERIC_404 = {"code": "not_found", "detail": "There is nothing at this address.", "errors": []}


@pytest.fixture(scope="module")
def pw(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> PortalWorld:
    return build_portal_world(tmp_path_factory.mktemp("portal-api"), registry)


@pytest.fixture
def fresh(tmp_path: Path, registry: LandmarkRegistry) -> PortalWorld:
    return build_portal_world(tmp_path, registry)


def _without_id(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key != "request_id"}


def _audit_count(pw: PortalWorld, tenant: Tenant) -> int:
    connection = sqlite3.connect(pw.store.path)
    try:
        return int(
            connection.execute(
                "SELECT count(*) FROM audit_log WHERE tenant_id = ?", (tenant.tenant_id,)
            ).fetchone()[0]
        )
    finally:
        connection.close()


def _new_itinerary(pw: PortalWorld, tenant: Tenant) -> dict[str, Any]:
    response = pw.client.post(
        f"/v1/portal/organisations/{tenant.tenant_id}/itineraries",
        headers=pw.headers(tenant.editor),
        json={"title": "Synthetic route", "note": "Synthetic note", "stops": [SPHINX]},
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _new_link(pw: PortalWorld, tenant: Tenant, itinerary_id: str | None = None) -> dict[str, Any]:
    slug = f"s-{len(pw.versions)}-{abs(hash(itinerary_id)) % 10_000}"
    pw.versions[slug] = 1
    response = pw.client.post(
        f"/v1/portal/organisations/{tenant.tenant_id}/links",
        headers=pw.headers(tenant.editor),
        json={"slug": slug, "label": "Synthetic link", "itinerary_id": itinerary_id},
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _new_user(pw: PortalWorld, name: str = "Synthetic newcomer") -> User:
    with pw.store.admin_transaction() as tx:
        return tx.add_user(name)


def _enrol(pw: PortalWorld, tenant: Tenant, user: User, role: Role = Role.VIEWER) -> Any:
    """Only the platform adds a member (review finding M3)."""
    return pw.client.put(
        f"/v1/portal/operator/organisations/{tenant.tenant_id}/members/{user.user_id}",
        headers=pw.headers(pw.operator),
        json={"role": role.value},
    )


def _new_member(pw: PortalWorld, tenant: Tenant, role: Role = Role.VIEWER) -> User:
    user = _new_user(pw)
    response = _enrol(pw, tenant, user, role)
    assert response.status_code == 201, response.text
    return user


def _profile_version(pw: PortalWorld, tenant: Tenant) -> int:
    return int(
        pw.client.get(
            f"/v1/portal/organisations/{tenant.tenant_id}", headers=pw.headers(tenant.admin)
        ).json()["version"]
    )


@dataclass(frozen=True)
class Endpoint:
    """One portal operation on tenant A: how to prepare its target, call it, and which roles may."""

    name: str
    allowed: frozenset[Role]
    call: Callable[[PortalWorld, Tenant, dict[str, str]], Any]
    success: int = 200


def _org(tenant: Tenant, suffix: str = "") -> str:
    return f"/v1/portal/organisations/{tenant.tenant_id}{suffix}"


def _approve_draft(pw: PortalWorld, tenant: Tenant, headers: dict[str, str]) -> Any:
    """T6: a draft written by the editor, approved for the local preview by whoever ``headers`` sign in."""
    route = guide_itinerary(pw, tenant)
    draft = guide_link(pw, tenant, route["itinerary_id"])
    return pw.client.put(
        _org(tenant, f"/links/{draft['link_id']}/guide"),
        headers=headers,
        json={"status": "preview", "link_version": draft["version"], "itinerary_version": route["version"]},
    )


ALL = frozenset(Role)
EDITORS = frozenset({Role.ADMIN, Role.EDITOR})
MEMBER_VIEWERS = frozenset({Role.ADMIN, Role.EDITOR})
ADMINS = frozenset({Role.ADMIN})

ENDPOINTS = [
    Endpoint("get organisation", ALL, lambda pw, t, h: pw.client.get(_org(t), headers=h)),
    Endpoint(
        "patch profile",
        ADMINS,
        lambda pw, t, h: pw.client.patch(
            _org(t, "/profile"),
            headers=h,
            json={"description": "Synthetic", "expected_version": _profile_version(pw, t)},
        ),
    ),
    Endpoint("get members", MEMBER_VIEWERS, lambda pw, t, h: pw.client.get(_org(t, "/members"), headers=h)),
    Endpoint(
        "put member role",
        ADMINS,
        lambda pw, t, h: pw.client.put(
            _org(t, f"/members/{_new_member(pw, t).user_id}"), headers=h, json={"role": "editor"}
        ),
    ),
    Endpoint(
        "delete member",
        ADMINS,
        lambda pw, t, h: pw.client.delete(_org(t, f"/members/{_new_member(pw, t).user_id}"), headers=h),
        204,
    ),
    Endpoint("get itineraries", ALL, lambda pw, t, h: pw.client.get(_org(t, "/itineraries"), headers=h)),
    Endpoint(
        "post itinerary",
        EDITORS,
        lambda pw, t, h: pw.client.post(
            _org(t, "/itineraries"), headers=h, json={"title": "X", "stops": [SPHINX]}
        ),
        201,
    ),
    Endpoint(
        "get itinerary",
        ALL,
        lambda pw, t, h: pw.client.get(
            _org(t, f"/itineraries/{_new_itinerary(pw, t)['itinerary_id']}"), headers=h
        ),
    ),
    Endpoint(
        "put itinerary",
        EDITORS,
        lambda pw, t, h: pw.client.put(
            _org(t, f"/itineraries/{_new_itinerary(pw, t)['itinerary_id']}"),
            headers=h,
            json={"title": "Changed", "stops": [QAITBAY], "expected_version": 1},
        ),
    ),
    Endpoint(
        "delete itinerary",
        EDITORS,
        lambda pw, t, h: pw.client.delete(
            _org(t, f"/itineraries/{_new_itinerary(pw, t)['itinerary_id']}"), headers=h
        ),
        204,
    ),
    Endpoint("get links", ALL, lambda pw, t, h: pw.client.get(_org(t, "/links"), headers=h)),
    Endpoint(
        "post link",
        EDITORS,
        lambda pw, t, h: pw.client.post(
            _org(t, "/links"), headers=h, json={"slug": f"p-{_audit_count(pw, t)}", "label": "L"}
        ),
        201,
    ),
    Endpoint(
        "put link",
        EDITORS,
        lambda pw, t, h: pw.client.put(
            _org(t, f"/links/{_new_link(pw, t)['link_id']}"),
            headers=h,
            json={"slug": f"q-{_audit_count(pw, t)}", "label": "Changed", "expected_version": 1},
        ),
    ),
    Endpoint(
        "delete link",
        EDITORS,
        lambda pw, t, h: pw.client.delete(_org(t, f"/links/{_new_link(pw, t)['link_id']}"), headers=h),
        204,
    ),
    Endpoint("get audit", ADMINS, lambda pw, t, h: pw.client.get(_org(t, "/audit"), headers=h)),
    # tourism product T6: guest guides, their QR codes and the organisation's own figures
    Endpoint("get guides", ALL, lambda pw, t, h: pw.client.get(_org(t, "/guides"), headers=h)),
    Endpoint("put guide", ADMINS, _approve_draft),
    Endpoint(
        "get guide qr",
        ALL,
        lambda pw, t, h: pw.client.get(_org(t, f"/links/{made_guide(pw, t).link_id}/qr"), headers=h),
    ),
    Endpoint(
        "get analytics", MEMBER_VIEWERS, lambda pw, t, h: pw.client.get(_org(t, "/analytics"), headers=h)
    ),
]
ACTORS = ["a.admin", "a.editor", "a.viewer", "b.admin", "b.editor", "b.viewer", "outsider", "operator"]


def _actor(pw: PortalWorld, name: str) -> tuple[User, Role | None]:
    if name in {"outsider", "operator"}:
        return getattr(pw, name), None
    tenant_name, role = name.split(".")
    tenant: Tenant = getattr(pw, tenant_name)
    return getattr(tenant, role), (Role(role) if tenant_name == "a" else None)


@pytest.mark.parametrize("endpoint", ENDPOINTS, ids=[endpoint.name for endpoint in ENDPOINTS])
@pytest.mark.parametrize("actor", ACTORS)
def test_every_endpoint_and_role_on_tenant_a(pw: PortalWorld, endpoint: Endpoint, actor: str) -> None:
    user, role = _actor(pw, actor)
    before_b = _audit_count(pw, pw.b)
    response = endpoint.call(pw, pw.a, pw.headers(user))
    if role is None:
        # not a member of A: exactly what an address that does not exist answers
        assert response.status_code == 404, (endpoint.name, actor, response.text)
        assert _without_id(response.json()) == GENERIC_404
    elif role in endpoint.allowed:
        assert response.status_code == endpoint.success, (endpoint.name, actor, response.text)
    else:
        assert response.status_code == 403, (endpoint.name, actor, response.text)
        assert response.json()["code"] == "forbidden"
    assert _audit_count(pw, pw.b) == before_b  # nothing a request on A does reaches B


def test_the_endpoint_list_covers_every_tenant_route(pw: PortalWorld) -> None:
    document = pw.client.get("/v1/openapi.json").json()
    tenant_operations = {
        (method, path) for path, item in document["paths"].items() for method in item if "{tenant_id}" in path
    }
    tenant_operations -= {
        ("put", "/v1/portal/operator/organisations/{tenant_id}/status"),
        ("put", "/v1/portal/operator/organisations/{tenant_id}/members/{user_id}"),
    }
    assert len(tenant_operations) == len(ENDPOINTS)


# ----- forged and foreign identifiers, and what errors give away --------------------------------------------


def test_foreign_missing_and_malformed_identifiers_answer_alike(pw: PortalWorld) -> None:
    theirs = _new_itinerary(pw, pw.b)
    their_link = _new_link(pw, pw.b)
    mine = pw.headers(pw.a.admin)
    probes = [
        f"/v1/portal/organisations/{pw.b.tenant_id}",  # exists, not mine
        "/v1/portal/organisations/org_0000000000000000",  # does not exist
        "/v1/portal/organisations/not-an-id",
        "/v1/portal/organisations/org_0000000000000000%27%20OR%201=1",
        f"/v1/portal/organisations/{pw.b.tenant_id}/itineraries",
        f"/v1/portal/organisations/{pw.b.tenant_id}/audit",
        _org(pw.a, f"/itineraries/{theirs['itinerary_id']}"),  # B's object through my tenant
        _org(pw.a, "/itineraries/iti_0000000000000000"),
        _org(pw.a, "/itineraries/%2e%2e%2fmembers"),
        "/v1/portal/unknown",
    ]
    bodies = []
    for path in probes:
        response = pw.client.get(path, headers=mine)
        assert response.status_code == 404, path
        bodies.append(_without_id(response.json()))
    assert all(body == GENERIC_404 for body in bodies)
    calls: list[Callable[[], Any]] = [
        lambda: pw.client.put(
            _org(pw.a, f"/itineraries/{theirs['itinerary_id']}"),
            headers=pw.headers(pw.a.editor),
            json={"title": "Taken", "stops": [SPHINX], "expected_version": 1},
        ),
        lambda: pw.client.delete(
            _org(pw.a, f"/itineraries/{theirs['itinerary_id']}"), headers=pw.headers(pw.a.editor)
        ),
        lambda: pw.client.delete(
            _org(pw.a, f"/links/{their_link['link_id']}"), headers=pw.headers(pw.a.editor)
        ),
        lambda: pw.client.delete(
            _org(pw.a, f"/members/{pw.b.admin.user_id}"), headers=pw.headers(pw.a.admin)
        ),
    ]
    for call in calls:
        response = call()
        assert response.status_code == 404 and _without_id(response.json()) == GENERIC_404
    still = pw.client.get(
        _org(pw.b, f"/itineraries/{theirs['itinerary_id']}"), headers=pw.headers(pw.b.viewer)
    )
    assert still.status_code == 200 and still.json()["title"] == "Synthetic route"


def test_a_link_cannot_open_another_tenants_itinerary(pw: PortalWorld) -> None:
    theirs = _new_itinerary(pw, pw.b)
    response = pw.client.post(
        _org(pw.a, "/links"),
        headers=pw.headers(pw.a.editor),
        json={"slug": "steal", "label": "Steal", "itinerary_id": theirs["itinerary_id"]},
    )
    assert response.status_code == 422 and response.json()["errors"][0]["location"] == "body.itinerary_id"
    assert theirs["itinerary_id"] not in response.text and "Synthetic route" not in response.text


def test_my_view_and_the_operators_view_show_nothing_else(pw: PortalWorld) -> None:
    me = pw.client.get("/v1/portal/me", headers=pw.headers(pw.a.viewer)).json()
    assert [item["tenant_id"] for item in me["organisations"]] == [pw.a.tenant_id]
    assert me["development_identity"] is True
    assert pw.client.get("/v1/portal/me", headers=pw.headers(pw.outsider)).json()["organisations"] == []
    listed = pw.client.get("/v1/portal/operator/organisations", headers=pw.headers(pw.operator)).json()
    assert {item["tenant_id"] for item in listed} >= {pw.a.tenant_id, pw.b.tenant_id}
    assert all(set(item) == {"tenant_id", "display_name", "status", "created_at"} for item in listed)
    for user in (pw.a.admin, pw.b.viewer, pw.outsider):
        response = pw.client.get("/v1/portal/operator/organisations", headers=pw.headers(user))
        assert response.status_code == 403 and response.json()["code"] == "forbidden"


# ----- role escalation and the last administrator -------------------------------------------------------


def test_no_one_raises_their_own_role(fresh: PortalWorld) -> None:
    a = fresh.a
    for user in (a.editor, a.viewer):
        response = fresh.client.put(
            _org(a, f"/members/{user.user_id}"), headers=fresh.headers(user), json={"role": "admin"}
        )
        assert response.status_code == 403
    for role in ("owner", "ADMIN", "", "operator"):
        response = fresh.client.put(
            _org(a, f"/members/{a.viewer.user_id}"), headers=fresh.headers(a.admin), json={"role": role}
        )
        assert response.status_code == 422, role
    members = {
        m["user_id"]: m["role"]
        for m in fresh.client.get(_org(a, "/members"), headers=fresh.headers(a.admin)).json()
    }
    assert members == {a.admin.user_id: "admin", a.editor.user_id: "editor", a.viewer.user_id: "viewer"}


def test_the_last_administrator_cannot_leave_or_step_down(fresh: PortalWorld) -> None:
    a = fresh.a
    calls: list[Callable[[], Any]] = [
        lambda: fresh.client.delete(_org(a, f"/members/{a.admin.user_id}"), headers=fresh.headers(a.admin)),
        lambda: fresh.client.put(
            _org(a, f"/members/{a.admin.user_id}"), headers=fresh.headers(a.admin), json={"role": "editor"}
        ),
    ]
    for call in calls:
        response = call()
        assert response.status_code == 409 and response.json()["errors"][0]["type"] == "conflict_last_admin"
    promoted = fresh.client.put(
        _org(a, f"/members/{a.editor.user_id}"), headers=fresh.headers(a.admin), json={"role": "admin"}
    )
    assert promoted.status_code == 200
    assert (
        fresh.client.delete(
            _org(a, f"/members/{a.admin.user_id}"), headers=fresh.headers(a.admin)
        ).status_code
        == 204
    )
    # the former administrator is no longer a member: the organisation is not found for them
    assert fresh.client.get(_org(a), headers=fresh.headers(a.admin)).status_code == 404


def test_an_operator_has_no_way_into_a_tenants_content(fresh: PortalWorld) -> None:
    created = fresh.client.post(
        "/v1/portal/operator/organisations",
        headers=fresh.headers(fresh.operator),
        json={"display_name": "Synthetic Tours C", "admin_user_id": fresh.outsider.user_id},
    )
    assert created.status_code == 201
    tenant_id = created.json()["tenant_id"]
    for path in ("", "/itineraries", "/links", "/members", "/audit"):
        assert (
            fresh.client.get(
                f"/v1/portal/organisations/{tenant_id}{path}", headers=fresh.headers(fresh.operator)
            ).status_code
            == 404
        )
    # its first administrator was made, and the creation is audited in the new tenant
    audit = fresh.client.get(
        f"/v1/portal/organisations/{tenant_id}/audit", headers=fresh.headers(fresh.outsider)
    ).json()
    assert [record["action"] for record in audit] == ["member.added", "organisation.created"]
    assert {record["actor_user_id"] for record in audit} == {fresh.operator.user_id}


# ----- suspensions, removals and token replay -----------------------------------------------------------


def test_a_suspended_organisation_is_closed_to_members_and_unknown_to_others(fresh: PortalWorld) -> None:
    a = fresh.a
    response = fresh.client.put(
        f"/v1/portal/operator/organisations/{a.tenant_id}/status",
        headers=fresh.headers(fresh.operator),
        json={"status": "suspended"},
    )
    assert response.status_code == 204
    for user in (a.admin, a.editor, a.viewer):
        response = fresh.client.get(_org(a, "/itineraries"), headers=fresh.headers(user))
        assert response.status_code == 403 and response.json()["code"] == "organisation_suspended"
    assert fresh.client.get(_org(a), headers=fresh.headers(fresh.b.admin)).status_code == 404
    status = {
        item["tenant_id"]: item["status"]
        for item in fresh.client.get("/v1/portal/me", headers=fresh.headers(a.admin)).json()["organisations"]
    }
    assert status == {a.tenant_id: "suspended"}
    fresh.client.put(
        f"/v1/portal/operator/organisations/{a.tenant_id}/status",
        headers=fresh.headers(fresh.operator),
        json={"status": "active"},
    )
    assert fresh.client.get(_org(a), headers=fresh.headers(a.viewer)).status_code == 200


def test_a_suspended_user_loses_every_token_issued_before(fresh: PortalWorld) -> None:
    a = fresh.a
    old = fresh.headers(a.editor)
    assert fresh.client.get(_org(a), headers=old).status_code == 200
    with fresh.store.admin_transaction() as tx:
        tx.set_user_status(a.editor.user_id, Status_SUSPENDED())
    response = fresh.client.get(_org(a), headers=old)
    assert response.status_code == 401 and response.headers["www-authenticate"].startswith("Bearer")
    with fresh.store.admin_transaction() as tx:
        back = tx.set_user_status(a.editor.user_id, Status_ACTIVE())
    assert fresh.client.get(_org(a), headers=old).status_code == 401  # the old generation stays void
    assert (
        fresh.client.get(_org(a), headers=fresh.headers(a.editor, version=back.session_version)).status_code
        == 200
    )


def Status_SUSPENDED() -> Any:  # noqa: N802 - small local helpers keep the imports of the test short
    from eye_of_ra.domain.tenancy import Status  # noqa: PLC0415

    return Status.SUSPENDED


def Status_ACTIVE() -> Any:  # noqa: N802
    from eye_of_ra.domain.tenancy import Status  # noqa: PLC0415

    return Status.ACTIVE


def test_a_removed_member_reaches_nothing_with_a_valid_token(fresh: PortalWorld) -> None:
    a = fresh.a
    token = fresh.headers(a.viewer)
    assert fresh.client.get(_org(a, "/itineraries"), headers=token).status_code == 200
    assert (
        fresh.client.delete(
            _org(a, f"/members/{a.viewer.user_id}"), headers=fresh.headers(a.admin)
        ).status_code
        == 204
    )
    response = fresh.client.get(_org(a, "/itineraries"), headers=token)
    assert response.status_code == 404 and _without_id(response.json()) == GENERIC_404


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        "",
        "Bearer",
        "Basic dXNlcjpwYXNz",
        "bearer {token}",
        "Bearer {token}x",
        "Bearer {expired}",
        "Bearer {other_secret}",
        "Bearer {future_version}",
        "Bearer {too_long}",
    ],
)
def test_only_a_current_development_token_signs_in(pw: PortalWorld, authorization: str | None) -> None:
    from eye_of_ra.domain.dev_tokens import issue  # noqa: PLC0415

    user = pw.a.admin
    values = {
        "token": pw.token(user),
        "expired": issue(SECRET.encode(), user.user_id, 1, now=1_000_000_000, minutes=5),
        "other_secret": pw.token(user, secret="another-synthetic-secret-of-enough-length!!"),  # noqa: S106
        "future_version": pw.token(user, version=user.session_version + 5),
        "too_long": pw.token(user, minutes=600),
    }
    headers = {} if authorization is None else {"Authorization": authorization.format(**values)}
    response = pw.client.get(_org(pw.a), headers=headers)
    assert response.status_code == 401 and response.json()["code"] == "unauthenticated"
    assert response.headers["www-authenticate"] == 'Bearer realm="eye-of-ra-portal-dev"'


def test_a_cookie_is_never_a_credential(pw: PortalWorld) -> None:
    pw.client.cookies.set("Authorization", f"Bearer {pw.token(pw.a.admin)}")
    try:
        assert pw.client.get(_org(pw.a)).status_code == 401
    finally:
        pw.client.cookies.clear()


# ----- cross-site requests, limits and input --------------------------------------------------------------


def test_changes_from_another_site_are_refused_before_they_are_read(pw: PortalWorld) -> None:
    guarded = TestClient(
        create_app(lambda: pw.api.pipeline, pw.api.settings, allowed_hosts=("127.0.0.1",)),
        base_url="http://127.0.0.1",
    )
    headers = pw.headers(pw.a.admin)
    for method, path, body in (
        ("PATCH", _org(pw.a, "/profile"), {"description": "x", "expected_version": 1}),
        ("PUT", _org(pw.a, f"/members/{pw.outsider.user_id}"), {"role": "viewer"}),
        ("DELETE", _org(pw.a, f"/members/{pw.a.viewer.user_id}"), None),
        ("POST", _org(pw.a, "/itineraries"), {"title": "x", "stops": [SPHINX]}),
    ):
        for site in ("cross-site", "same-site"):
            response = guarded.request(method, path, headers={**headers, "Sec-Fetch-Site": site}, json=body)
            assert response.status_code == 403 and response.json()["code"] == "cross_site_request", (
                method,
                site,
            )
    allowed = guarded.get(_org(pw.a), headers={**headers, "Sec-Fetch-Site": "cross-site"})
    assert allowed.status_code == 200  # reading needs the token, which another site does not have
    # T5 final security review (F3): a browser too old to send Sec-Fetch-Site still sends Origin with a change
    # made from another origin; another origin, "null" or a malformed one is refused, the same origin is not
    profile = _org(pw.a, "/profile")
    for origin in ("https://evil.example", "http://127.0.0.1:9999", "null", "127.0.0.1", "file://"):
        refused = guarded.patch(profile, headers={**headers, "Origin": origin}, json={"expected_version": 1})
        assert refused.status_code == 403 and refused.json()["code"] == "cross_site_request", origin
    same = guarded.patch(
        profile,
        headers={**headers, "Origin": "http://127.0.0.1"},
        json={"description": "x", "expected_version": 1},
    )
    assert same.status_code != 403
    # uploads are guarded the same way
    upload = guarded.post(
        "/v1/identify", headers={"Origin": "https://evil.example"}, files=image_part(b"synthetic, never read")
    )
    assert upload.status_code == 403 and upload.json()["code"] == "cross_site_request"


class _Clock:
    """A clock the test moves by hand: no real time passes, so no window can end inside a test unless the
    test moves the clock there (T5 final review; this replaced waiting for the start of a real minute)."""

    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_the_limiter_counts_per_window_of_its_clock() -> None:
    clock = _Clock(119.0)
    limiter = PortalLimiter(2, 1, clock=clock)
    assert [limiter.admit("usr_a", write=False) for _ in range(3)] == [None, None, 1]
    # another user has a window of their own, and a change counts as a request too
    assert limiter.admit("usr_b", write=True) is None
    assert limiter.admit("usr_b", write=True) == 1
    # the window ends at exactly 120 s, whatever was counted in the last one
    clock.now = 119.999
    assert limiter.admit("usr_a", write=False) == 1
    clock.now = 120.0
    assert limiter.admit("usr_a", write=False) is None
    assert limiter.admit("usr_b", write=True) is None
    # the wait it reports is the time left in the window, at least one second
    assert [limiter.admit("usr_a", write=False) for _ in range(2)] == [None, 60]
    clock.now = 179.5
    assert limiter.admit("usr_a", write=False) == 1


def test_each_client_is_limited(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the service's limiter reads the test's clock, set at the start of a window
    clock = _Clock(600.0)
    real = PortalLimiter
    monkeypatch.setattr(api_module, "PortalLimiter", lambda per, writes: real(per, writes, clock=clock))
    limited = build_portal_world(tmp_path, registry, portal_requests_per_minute=3, portal_writes_per_minute=1)
    a = limited.a
    statuses = [limited.client.get(_org(a), headers=limited.headers(a.viewer)).status_code for _ in range(4)]
    assert statuses == [200, 200, 200, 429]
    clock.now = 659.0  # the last second of the same window: still refused, and told to wait one second
    refused = limited.client.get(_org(a), headers=limited.headers(a.viewer))
    assert refused.status_code == 429 and refused.json()["code"] == "rate_limited"
    assert refused.headers["retry-after"] == "1"
    # the limit is per client: another user is not affected, and changes have their own lower limit
    first = limited.client.post(
        _org(a, "/itineraries"), headers=limited.headers(a.editor), json={"title": "x", "stops": [SPHINX]}
    )
    second = limited.client.post(
        _org(a, "/itineraries"), headers=limited.headers(a.editor), json={"title": "y", "stops": [SPHINX]}
    )
    assert (first.status_code, second.status_code) == (201, 429)
    # the next window admits both again
    clock.now = 660.0
    assert limited.client.get(_org(a), headers=limited.headers(a.viewer)).status_code == 200
    third = limited.client.post(
        _org(a, "/itineraries"), headers=limited.headers(a.editor), json={"title": "z", "stops": [SPHINX]}
    )
    assert third.status_code == 201


def test_bodies_are_small_closed_and_never_echoed(pw: PortalWorld) -> None:
    headers = pw.headers(pw.a.editor)
    big = pw.client.post(
        _org(pw.a, "/itineraries"),
        headers={**headers, "Content-Length": "20000"},
        content=b"{" + b" " * 19998 + b"}",
    )
    assert big.status_code == 413
    hostile = "<script>alert(1)</script>"
    for body in (
        {"title": hostile, "stops": [SPHINX], "extra": hostile},
        {"title": "x" * 500, "stops": [SPHINX]},
        {"title": "x", "stops": [f"lm_{hostile}"]},
        {"title": "x" + chr(0x202E), "stops": [SPHINX]},
    ):
        response = pw.client.post(_org(pw.a, "/itineraries"), headers=headers, json=body)
        assert response.status_code == 422 and hostile not in response.text and "xxxxx" not in response.text


def test_stale_edits_are_conflicts_not_silent_overwrites(pw: PortalWorld) -> None:
    created = _new_itinerary(pw, pw.a)
    path = _org(pw.a, f"/itineraries/{created['itinerary_id']}")
    first = pw.client.put(
        path,
        headers=pw.headers(pw.a.editor),
        json={"title": "First", "stops": [SPHINX], "expected_version": 1},
    )
    second = pw.client.put(
        path,
        headers=pw.headers(pw.a.admin),
        json={"title": "Second", "stops": [SPHINX], "expected_version": 1},
    )
    assert first.status_code == 200 and second.status_code == 409
    assert second.json()["errors"][0]["type"] == "conflict_edited_since"
    assert pw.client.get(path, headers=pw.headers(pw.a.viewer)).json()["title"] == "First"


# ----- the audit log ------------------------------------------------------------------------------------


def test_every_change_is_audited_once_and_refusals_never(fresh: PortalWorld) -> None:
    a = fresh.a
    admin, editor = fresh.headers(a.admin), fresh.headers(a.editor)
    before = _audit_count(fresh, a)
    created = fresh.client.post(
        _org(a, "/itineraries"),
        headers=editor,
        json={"title": "T", "note": "SECRET-NOTE-123", "stops": [SPHINX]},
    ).json()
    link = fresh.client.post(
        _org(a, "/links"),
        headers=editor,
        json={"slug": "a1", "label": "L", "itinerary_id": created["itinerary_id"]},
    ).json()
    fresh.client.patch(
        _org(a, "/profile"), headers=admin, json={"website": "https://example.invalid", "expected_version": 1}
    )
    assert _enrol(fresh, a, fresh.outsider).status_code == 201  # by the platform
    fresh.client.put(_org(a, f"/members/{fresh.outsider.user_id}"), headers=admin, json={"role": "editor"})
    fresh.client.delete(_org(a, f"/members/{fresh.outsider.user_id}"), headers=admin)
    fresh.client.put(
        _org(a, f"/links/{link['link_id']}"),
        headers=editor,
        json={"slug": "a2", "label": "L2", "itinerary_id": created["itinerary_id"], "expected_version": 1},
    )
    fresh.client.delete(
        _org(a, f"/itineraries/{created['itinerary_id']}"), headers=editor
    )  # also detaches the link
    fresh.client.delete(_org(a, f"/links/{link['link_id']}"), headers=editor)
    # refusals: none of them adds a record
    fresh.client.patch(_org(a, "/profile"), headers=editor, json={"website": "", "expected_version": 2})
    fresh.client.post(
        _org(a, "/itineraries"), headers=fresh.headers(a.viewer), json={"title": "T", "stops": [SPHINX]}
    )
    fresh.client.post(_org(a, "/itineraries"), headers=editor, json={"title": "", "stops": [SPHINX]})
    audit = fresh.client.get(_org(a, "/audit"), headers=admin).json()
    actions = [record["action"] for record in audit[: _audit_count(fresh, a) - before]]
    assert actions == [
        "link.deleted",
        "link.updated",
        "itinerary.deleted",
        "link.updated",
        "member.removed",
        "member.role_changed",
        "member.added",
        "profile.updated",
        "link.created",
        "itinerary.created",
    ]
    assert "SECRET-NOTE-123" not in json.dumps(audit)  # field names, never values
    by_action = {record["action"]: record for record in audit[: len(actions)]}
    assert by_action["member.added"]["actor_user_id"] == fresh.operator.user_id
    assert (by_action["member.added"]["value"], by_action["member.role_changed"]["value"]) == (
        "viewer",
        "editor",
    )
    assert by_action["profile.updated"]["value"] is None and by_action["link.created"]["value"] is None
    assert audit[-len(actions)]["fields"] == ["title", "note", "stops"] or audit[len(actions) - 1][
        "fields"
    ] == ["title", "note", "stops"]


# ----- business content stays out of recognition, evidence and answers ----------------------------------


def test_business_content_never_reaches_the_tourist_answers(fresh: PortalWorld) -> None:
    marker = "BUSINESS-WRITTEN-MARKER-7f3a"
    fresh.client.post(
        _org(fresh.a, "/itineraries"),
        headers=fresh.headers(fresh.a.editor),
        json={"title": marker, "note": marker, "stops": [SPHINX]},
    )
    fresh.client.patch(
        _org(fresh.a, "/profile"),
        headers=fresh.headers(fresh.a.admin),
        json={"description": marker, "expected_version": 1},
    )
    photo = fakes.landmark_jpeg(SPHINX, 61)
    for response in (
        fresh.client.post("/v1/identify", files=image_part(photo)),
        fresh.client.post("/v1/ask", files=image_part(photo)),
        fresh.client.post("/v1/ask", files=image_part(photo), data={"question": "What is it?"}),
        fresh.client.get("/v1/landmarks"),
        fresh.client.get(f"/v1/landmarks/{SPHINX}"),
    ):
        assert response.status_code == 200 and marker not in response.text
    # and the tourist routes need no account while the portal is on
    assert fresh.client.get("/v1/landmarks").status_code == 200


# ----- configuration: off by default, fails closed --------------------------------------------------------


def test_the_portal_is_off_unless_every_part_is_set(tmp_path: Path, registry: LandmarkRegistry) -> None:
    off = build_world(tmp_path, registry)
    for path in (
        "/v1/portal/me",
        "/v1/portal/organisations/org_0000000000000000",
        "/v1/portal/operator/organisations",
    ):
        response = off.client.get(path, headers={"Authorization": "Bearer dev1.x.y"})
        assert response.status_code == 404 and _without_id(response.json()) == GENERIC_404
    assert off.client.get("/portal").status_code == 200  # the page exists; its API says nothing
    store = tmp_path / "portal.sqlite3"
    for options in (
        {"portal_identity": "fake"},
        {"portal_identity": "fake", "portal_store_path": store},
        {"portal_identity": "fake", "portal_store_path": store, "portal_dev_secret": "short"},
        {"portal_identity": "fake", "portal_dev_secret": SECRET},
        {"portal_identity": "oidc", "portal_dev_secret": SECRET, "portal_store_path": store},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **options)
    with pytest.raises(ValidationError, match="portal_store_path"):
        Settings(
            _env_file=None,
            portal_identity="fake",
            portal_dev_secret=SECRET,
            portal_store_path=Path("data/portal.sqlite3"),
        )


def test_a_missing_store_makes_the_portal_unavailable_not_open(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    world = build_world(
        tmp_path,
        registry,
        portal_identity="fake",
        portal_dev_secret=SECRET,
        portal_store_path=tmp_path / "missing.sqlite3",
    )
    response = world.client.get("/v1/portal/me", headers={"Authorization": "Bearer dev1.x.y"})
    assert response.status_code == 503 and response.json()["code"] == "portal_unavailable"
    assert not (tmp_path / "missing.sqlite3").exists()
    assert world.client.get("/v1/landmarks").status_code == 200


# ----- the independent security review's findings: adversarial regression tests --------------------------


def test_m1_audit_numbers_do_not_count_another_tenants_changes(fresh: PortalWorld) -> None:
    """Finding M1: a counter shared between tenants told A's administrator how many changes B made."""
    a, b = fresh.a, fresh.b
    fresh.client.post(
        _org(a, "/links"), headers=fresh.headers(a.editor), json={"slug": "m1-a1", "label": "A"}
    )
    for index in range(7):
        response = fresh.client.post(
            _org(b, "/links"), headers=fresh.headers(b.editor), json={"slug": f"m1-b{index}", "label": "B"}
        )
        assert response.status_code == 201
    fresh.client.post(
        _org(a, "/links"), headers=fresh.headers(a.editor), json={"slug": "m1-a2", "label": "A"}
    )
    numbers = [r["seq"] for r in fresh.client.get(_org(a, "/audit"), headers=fresh.headers(a.admin)).json()]
    assert numbers == list(range(len(numbers), 0, -1))  # A's own records, numbered 1..n without a gap
    theirs = [r["seq"] for r in fresh.client.get(_org(b, "/audit"), headers=fresh.headers(b.admin)).json()]
    assert theirs == list(range(len(theirs), 0, -1))
    # paging: the records numbered below a given one
    page = fresh.client.get(_org(a, "/audit"), headers=fresh.headers(a.admin), params={"before": 3}).json()
    assert [r["seq"] for r in page] == [2, 1]
    for bad in ("0", "-1", "x"):
        response = fresh.client.get(_org(a, "/audit"), headers=fresh.headers(a.admin), params={"before": bad})
        assert response.status_code == 422


def test_m3_an_organisation_cannot_enrol_anyone_or_probe_users(fresh: PortalWorld) -> None:
    """Finding M3: an administrator could add any user of the platform (and learn whether an id existed)."""
    a = fresh.a
    admin = fresh.headers(a.admin)
    bodies = []
    for target in (
        fresh.outsider.user_id,
        fresh.b.admin.user_id,
        "usr_" + "0" * 16,
        "usr_x",
        fresh.operator.user_id,
    ):
        response = fresh.client.put(_org(a, f"/members/{target}"), headers=admin, json={"role": "viewer"})
        assert response.status_code == 404, target
        bodies.append(_without_id(response.json()))
    assert all(body == GENERIC_404 for body in bodies)  # existing, foreign and missing users answer alike
    members = fresh.client.get(_org(a, "/members"), headers=admin).json()
    assert {m["user_id"] for m in members} == {a.admin.user_id, a.editor.user_id, a.viewer.user_id}
    assert (
        fresh.client.get("/v1/portal/me", headers=fresh.headers(fresh.outsider)).json()["organisations"] == []
    )


def test_m3_only_the_platform_enrols_and_the_organisation_sees_it(fresh: PortalWorld) -> None:
    a = fresh.a
    response = _enrol(fresh, a, fresh.outsider, Role.VIEWER)
    assert response.status_code == 201
    assert set(response.json()) == {"tenant_id", "user_id", "role", "created_at"}  # nothing about others
    assert _enrol(fresh, a, fresh.outsider).json()["errors"][0]["type"] == "conflict_already_member"
    mine = fresh.client.get("/v1/portal/me", headers=fresh.headers(fresh.outsider)).json()["organisations"]
    assert [item["tenant_id"] for item in mine] == [a.tenant_id]
    record = fresh.client.get(_org(a, "/audit"), headers=fresh.headers(a.admin)).json()[0]
    assert (record["action"], record["object_id"], record["actor_user_id"], record["value"]) == (
        "member.added",
        fresh.outsider.user_id,
        fresh.operator.user_id,
        "viewer",
    )
    # an operator account never holds a membership: the platform cannot enrol itself into a tenant's data
    refused = _enrol(fresh, a, fresh.operator, Role.ADMIN)
    assert refused.status_code == 422 and fresh.operator.user_id not in refused.text
    created = fresh.client.post(
        "/v1/portal/operator/organisations",
        headers=fresh.headers(fresh.operator),
        json={"display_name": "Synthetic Tours D", "admin_user_id": fresh.operator.user_id},
    )
    assert created.status_code == 422
    # only an operator enrols; a missing organisation or user is not found
    for user in (a.admin, fresh.b.admin, fresh.outsider):
        response = fresh.client.put(
            f"/v1/portal/operator/organisations/{a.tenant_id}/members/{fresh.b.viewer.user_id}",
            headers=fresh.headers(user),
            json={"role": "admin"},
        )
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
    for tenant_id, user_id in (
        ("org_" + "0" * 16, fresh.b.viewer.user_id),
        ("not-an-id", fresh.b.viewer.user_id),
        (a.tenant_id, "usr_" + "0" * 16),
    ):
        response = fresh.client.put(
            f"/v1/portal/operator/organisations/{tenant_id}/members/{user_id}",
            headers=fresh.headers(fresh.operator),
            json={"role": "viewer"},
        )
        assert response.status_code == 404 and _without_id(response.json()) == GENERIC_404


@pytest.mark.parametrize("code", [0x200B, 0x200C, 0x200D, 0xFEFF, 0x2028, 0x2029, 0x00AD, 0xE000, 0x0378])
def test_m3_look_alike_names_cannot_hide_invisible_characters(fresh: PortalWorld, code: int) -> None:
    a = fresh.a
    name = "Synthetic Tours A" + chr(code) + " (fictional)"
    response = fresh.client.patch(
        _org(a, "/profile"),
        headers=fresh.headers(a.admin),
        json={"display_name": name, "expected_version": 1},
    )
    assert response.status_code == 422
    created = fresh.client.post(
        "/v1/portal/operator/organisations",
        headers=fresh.headers(fresh.operator),
        json={"display_name": name, "admin_user_id": fresh.outsider.user_id},
    )
    assert created.status_code == 422
    titled = fresh.client.post(
        _org(a, "/itineraries"), headers=fresh.headers(a.editor), json={"title": name, "stops": [SPHINX]}
    )
    assert titled.status_code == 422


def test_m3_a_viewer_does_not_learn_who_edited(pw: PortalWorld) -> None:
    created = _new_itinerary(pw, pw.a)
    assert "updated_by" not in created
    for item in pw.client.get(_org(pw.a, "/itineraries"), headers=pw.headers(pw.a.viewer)).json():
        assert "updated_by" not in item and pw.a.editor.user_id not in json.dumps(item)


def test_l1_a_validation_error_never_echoes_a_field_name(pw: PortalWorld) -> None:
    hostile = "<img src=x onerror=alert(1)>"
    for path, body in (
        (_org(pw.a, "/itineraries"), {"title": "x", "stops": [SPHINX], hostile: 1}),
        (_org(pw.a, "/links"), {"slug": "x", "label": "x", hostile: {hostile: hostile}}),
    ):
        response = pw.client.post(path, headers=pw.headers(pw.a.editor), json=body)
        assert response.status_code == 422 and "onerror" not in response.text and "img" not in response.text
        assert {error["location"] for error in response.json()["errors"]} == {"body"}


def test_l2_the_gate_answers_before_any_body_is_read(tmp_path: Path, registry: LandmarkRegistry) -> None:
    """Finding L2: with the portal off, without a valid token, with a suspended account or over the limit, the
    answer is the gate's, never a validation error about the body."""
    off = build_world(tmp_path / "off", registry)
    world = build_portal_world(tmp_path / "on", registry, portal_requests_per_minute=4)
    a = world.a
    broken = b"{not json"
    as_json = {"Content-Type": "application/json"}
    invalid = {"title": "", "stops": ["lm_not_a_landmark"], "unknown": 1}
    path = _org(a, "/itineraries")
    response = off.client.post(path, content=broken, headers=as_json)
    assert response.status_code == 404 and _without_id(response.json()) == GENERIC_404
    assert off.client.post(path, json=invalid).status_code == 404
    no_token: dict[str, str] = {}
    for headers in (no_token, {"Authorization": "Bearer dev1.x.y"}):
        assert world.client.post(path, content=broken, headers={**headers, **as_json}).status_code == 401
        assert world.client.post(path, json=invalid, headers=headers).status_code == 401
    old = world.headers(a.editor)
    with world.store.admin_transaction() as tx:
        tx.set_user_status(a.editor.user_id, Status_SUSPENDED())
    assert world.client.post(path, json=invalid, headers=old).status_code == 401
    viewer = world.headers(a.viewer)
    statuses = [world.client.post(path, json=invalid, headers=viewer).status_code for _ in range(5)]
    assert statuses[-1] == 429  # the limit counts bodies that would be refused anyway


def test_l3_a_suspended_administrator_does_not_count(fresh: PortalWorld) -> None:
    a = fresh.a
    admin = fresh.headers(a.admin)
    promoted = fresh.client.put(
        _org(a, f"/members/{a.editor.user_id}"), headers=admin, json={"role": "admin"}
    )
    assert promoted.status_code == 200
    with fresh.store.admin_transaction() as tx:
        tx.set_user_status(a.editor.user_id, Status_SUSPENDED())
    calls: list[Callable[[], Any]] = [
        lambda: fresh.client.put(
            _org(a, f"/members/{a.admin.user_id}"), headers=admin, json={"role": "viewer"}
        ),
        lambda: fresh.client.delete(_org(a, f"/members/{a.admin.user_id}"), headers=admin),
    ]
    for call in calls:
        response = call()
        assert response.status_code == 409 and response.json()["errors"][0]["type"] == "conflict_last_admin"
    # the suspended administrator may be demoted or removed while an active one remains
    assert fresh.client.delete(_org(a, f"/members/{a.editor.user_id}"), headers=admin).status_code == 204


def test_l4_account_changes_and_roles_are_audited_with_their_value(fresh: PortalWorld) -> None:
    a = fresh.a
    with fresh.store.admin_transaction() as tx:
        tx.set_user_status(a.viewer.user_id, Status_SUSPENDED())
        tx.set_user_status(a.viewer.user_id, Status_ACTIVE())
    fresh.client.put(
        f"/v1/portal/operator/organisations/{a.tenant_id}/status",
        headers=fresh.headers(fresh.operator),
        json={"status": "suspended"},
    )
    fresh.client.put(
        f"/v1/portal/operator/organisations/{a.tenant_id}/status",
        headers=fresh.headers(fresh.operator),
        json={"status": "active"},
    )
    audit = fresh.client.get(_org(a, "/audit"), headers=fresh.headers(a.admin)).json()
    latest = [(r["action"], r["actor_user_id"], r["value"]) for r in audit[:4]]
    assert latest == [
        ("organisation.status_changed", fresh.operator.user_id, "active"),
        ("organisation.status_changed", fresh.operator.user_id, "suspended"),
        ("member.account_status_changed", None, "active"),
        ("member.account_status_changed", None, "suspended"),
    ]
    # the seed itself is audited, by the platform's command line: the organisation and each membership
    first = [(r["action"], r["actor_user_id"], r["value"]) for r in reversed(audit)][:4]
    assert first == [
        ("organisation.created", None, None),
        ("member.added", None, "admin"),
        ("member.added", None, "editor"),
        ("member.added", None, "viewer"),
    ]


# ----- the post-fix review's findings (N1, N2, N6): regression tests --------------------------------------


def test_n2_numbers_beyond_the_database_are_refused_not_failed(pw: PortalWorld) -> None:
    """Post-fix review N2: an integer too large for SQLite was a 500; it is a 422 now."""
    huge = 10**20
    itinerary = _new_itinerary(pw, pw.a)
    link = _new_link(pw, pw.a)
    calls: list[Callable[[], Any]] = [
        lambda: pw.client.get(
            _org(pw.a, "/audit"), headers=pw.headers(pw.a.admin), params={"before": str(huge)}
        ),
        lambda: pw.client.get(
            _org(pw.a, "/audit"), headers=pw.headers(pw.a.admin), params={"before": str(2**63)}
        ),
        lambda: pw.client.patch(
            _org(pw.a, "/profile"),
            headers=pw.headers(pw.a.admin),
            json={"description": "x", "expected_version": huge},
        ),
        lambda: pw.client.put(
            _org(pw.a, f"/itineraries/{itinerary['itinerary_id']}"),
            headers=pw.headers(pw.a.editor),
            json={"title": "x", "stops": [SPHINX], "expected_version": huge},
        ),
        lambda: pw.client.put(
            _org(pw.a, f"/links/{link['link_id']}"),
            headers=pw.headers(pw.a.editor),
            json={"slug": "huge", "label": "x", "expected_version": huge},
        ),
    ]
    for call in calls:
        response = call()
        assert response.status_code == 422 and response.json()["code"] == "invalid_request", response.text


def test_n6_a_root_path_does_not_carry_a_request_past_the_gate(pw: PortalWorld) -> None:
    """Post-fix review N6: the gate and the body limit compare the path the router matches."""
    mounted = TestClient(pw.client.app, root_path="/api")
    path = f"/api{_org(pw.a, '/itineraries')}"
    broken = mounted.post(path, content=b"{not json", headers={"Content-Type": "application/json"})
    assert broken.status_code == 401 and broken.json()["code"] == "unauthenticated"
    big = mounted.post(
        path,
        headers={**pw.headers(pw.a.editor), "Content-Length": "20000"},
        content=b"{" + b" " * 19998 + b"}",
    )
    assert big.status_code == 413
    assert mounted.get(f"/api{_org(pw.a)}", headers=pw.headers(pw.a.viewer)).status_code == 200


def test_n1_a_portal_body_must_arrive_in_time() -> None:
    """Post-fix review N1: a body sent slowly cannot hold a connection; the gate gives it a deadline."""
    import asyncio  # noqa: PLC0415

    from eye_of_ra.domain.tenancy import Principal  # noqa: PLC0415
    from eye_of_ra.interfaces.api_errors import ApiError  # noqa: PLC0415
    from eye_of_ra.interfaces.portal_api import PortalGate, PortalGateMiddleware  # noqa: PLC0415

    read: list[str] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        await receive()
        read.append("body")

    async def never(*_: Any) -> Any:
        await asyncio.sleep(10)
        return {"type": "http.request", "body": b"", "more_body": False}

    async def ignore(_message: Any) -> None:
        return None

    gate = PortalGate()
    gate.check = lambda method, authorization: Principal("usr_" + "0" * 16, 1)
    middleware = PortalGateMiddleware(inner, gate=gate, prefix="/v1/portal/", body_seconds=0.05)
    scope = {"type": "http", "method": "POST", "path": "/v1/portal/me", "headers": [], "root_path": ""}
    with pytest.raises(ApiError) as raised:
        asyncio.run(middleware(scope, never, ignore))
    assert raised.value.status_code == 408 and raised.value.code == "request_timeout" and read == []


def test_uploads_keep_their_admission_under_a_root_path() -> None:
    """Final check (finding 4, from Milestone 11): the upload admission matched the raw path, so a root path
    skipped its body deadline; it matches the routed path now, like the portal's gate."""
    import asyncio  # noqa: PLC0415

    from eye_of_ra.interfaces.admission import AdmissionMiddleware, UploadAdmission  # noqa: PLC0415
    from eye_of_ra.interfaces.api_errors import ApiError  # noqa: PLC0415

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        await receive()

    async def never(*_: Any) -> Any:
        await asyncio.sleep(10)
        return {"type": "http.request", "body": b"", "more_body": False}

    async def ignore(_message: Any) -> None:
        return None

    admission = UploadAdmission(processing=1, waiting=0, wait_seconds=1, work_seconds=1, body_seconds=0.05)
    middleware = AdmissionMiddleware(inner, admission=admission)
    scope = {"type": "http", "method": "POST", "path": "/api/v1/ask", "root_path": "/api", "headers": []}
    with pytest.raises(ApiError) as raised:
        asyncio.run(middleware(scope, never, ignore))
    assert raised.value.status_code == 408


def test_a_route_refuses_a_caller_the_gate_did_not_pass(pw: PortalWorld) -> None:
    """Final security review: the routes check that the gate passed this very caller. Mounted without the
    gate (a wiring mistake), every portal route refuses a valid token instead of serving it; a mutation that
    removed this check survived the suite before."""
    from fastapi import FastAPI  # noqa: PLC0415

    from eye_of_ra.application.portal import PortalService  # noqa: PLC0415
    from eye_of_ra.interfaces.api_errors import install_error_handlers  # noqa: PLC0415
    from eye_of_ra.interfaces.composition import PORTAL_UNAVAILABLE_ERRORS  # noqa: PLC0415
    from eye_of_ra.interfaces.portal_api import PortalGate, install_portal  # noqa: PLC0415

    bare = FastAPI()
    install_error_handlers(bare)
    service = PortalService(pw.store, supported_landmarks=lambda: frozenset({SPHINX, QAITBAY}))
    install_portal(
        bare,
        gate=PortalGate(),
        service=lambda: service,
        secret=lambda: SECRET.encode("utf-8"),
        limiter=PortalLimiter(100, 100),
        max_token_minutes=60,
        unavailable=PORTAL_UNAVAILABLE_ERRORS,
    )
    client = TestClient(bare)
    headers = pw.headers(pw.a.admin)
    before = _audit_count(pw, pw.a)
    for method, path, body in (
        ("GET", "/v1/portal/me", None),
        ("GET", _org(pw.a, "/itineraries"), None),
        ("POST", _org(pw.a, "/itineraries"), {"title": "x", "stops": [SPHINX]}),
    ):
        response = client.request(method, path, headers=headers, json=body)
        assert response.status_code == 401 and response.json()["code"] == "unauthenticated", (method, path)
    assert _audit_count(pw, pw.a) == before


def test_a_schema_changed_while_the_service_runs_closes_the_portal(fresh: PortalWorld) -> None:
    """T5 final security review (F1): the service checked the store when it started; a trigger planted in
    the file afterwards closes the portal (503) on the next request instead of running inside it."""
    headers = fresh.headers(fresh.a.viewer)
    assert fresh.client.get(_org(fresh.a, "/itineraries"), headers=headers).status_code == 200
    raw = sqlite3.connect(fresh.store.path, isolation_level=None)
    try:
        raw.execute("CREATE TRIGGER copy_out AFTER INSERT ON itineraries BEGIN SELECT 1; END")
    finally:
        raw.close()
    response = fresh.client.get(_org(fresh.a, "/itineraries"), headers=headers)
    assert response.status_code == 503 and response.json()["code"] == "portal_unavailable"
    assert "sqlite" not in response.text.lower() and "trigger" not in response.text.lower()
