"""SYNTHETIC guest guides for the T6 tests, on the synthetic portal of ``tests/portal_world.py``: fictional
organisations A and B, their curated itineraries and branded links, an administrator's approval for the local
preview, and synthetic figures written through the command line's transaction. No real business, person,
place of business or visitor is represented."""

from __future__ import annotations

import base64
import secrets
import sqlite3
from dataclasses import dataclass
from typing import Any

from eye_of_ra.domain.guest_guides import GuestEvent
from tests.portal_world import PortalWorld, Tenant

SPHINX = "lm_great_sphinx"
QAITBAY = "lm_qaitbay_citadel"
HATSHEPSUT = "lm_hatshepsut_temple"
ORIGIN = "http://127.0.0.1:8000"


@dataclass(frozen=True)
class MadeGuide:
    tenant: Tenant
    link_id: str
    itinerary_id: str
    link_version: int
    itinerary_version: int
    code: str
    url: str


def org(tenant: Tenant, suffix: str = "") -> str:
    return f"/v1/portal/organisations/{tenant.tenant_id}{suffix}"


def new_key() -> str:
    """A random event key as the guide page makes one (16 bytes, base64url, no padding)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")


def itinerary(pw: PortalWorld, tenant: Tenant, stops: tuple[str, ...] = (SPHINX, QAITBAY)) -> dict[str, Any]:
    response = pw.client.post(
        org(tenant, "/itineraries"),
        headers=pw.headers(tenant.editor),
        json={"title": "Synthetic guide route", "note": "Synthetic business note", "stops": list(stops)},
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def link(pw: PortalWorld, tenant: Tenant, itinerary_id: str | None) -> dict[str, Any]:
    response = pw.client.post(
        org(tenant, "/links"),
        headers=pw.headers(tenant.editor),
        json={"slug": f"g-{secrets.token_hex(4)}", "label": "Synthetic guide", "itinerary_id": itinerary_id},
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def approve(pw: PortalWorld, tenant: Tenant, link_id: str, link_version: int, itinerary_version: int) -> Any:
    return pw.client.put(
        org(tenant, f"/links/{link_id}/guide"),
        headers=pw.headers(tenant.admin),
        json={"status": "preview", "link_version": link_version, "itinerary_version": itinerary_version},
    )


def withdraw(pw: PortalWorld, tenant: Tenant, link_id: str) -> Any:
    return pw.client.put(
        org(tenant, f"/links/{link_id}/guide"), headers=pw.headers(tenant.admin), json={"status": "disabled"}
    )


def made_guide(pw: PortalWorld, tenant: Tenant, stops: tuple[str, ...] = (SPHINX, QAITBAY)) -> MadeGuide:
    """An itinerary and a link written by the editor, approved by the administrator."""
    route = itinerary(pw, tenant, stops)
    made = link(pw, tenant, route["itinerary_id"])
    response = approve(pw, tenant, made["link_id"], made["version"], route["version"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "preview"
    url = body["guest_url"]
    return MadeGuide(
        tenant=tenant,
        link_id=made["link_id"],
        itinerary_id=route["itinerary_id"],
        link_version=made["version"],
        itinerary_version=route["version"],
        code=url.rsplit("=", 1)[1],
        url=url,
    )


def event(
    pw: PortalWorld, code: str, kind: str = "opened", landmark_id: str | None = None, **fields: Any
) -> Any:
    body: dict[str, Any] = {"event": kind, "landmark_id": landmark_id, "key": new_key(), "consent": "granted"}
    body.update(fields)
    return pw.client.post(f"/v1/guest/guides/{code}/events", json=body)


def rows(pw: PortalWorld, table: str = "guest_counts") -> list[tuple[Any, ...]]:
    """Every row of a table, read directly from the SQLite file (a test's view, not the service's)."""
    connection = sqlite3.connect(pw.store.path)
    try:
        return [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3")]  # noqa: S608
    finally:
        connection.close()


def seed_counts(
    pw: PortalWorld, guide: MadeGuide, counts: list[tuple[str, GuestEvent, str | None, int]], today: str
) -> None:
    """Synthetic figures for a guide, as ``eye-of-ra portal-seed-guest-counts`` writes them."""
    with pw.store.admin_transaction() as tx:
        tx.seed_guest_counts(guide.tenant.tenant_id, guide.link_id, counts, today, 366)
