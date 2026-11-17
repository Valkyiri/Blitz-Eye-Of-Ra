"""The partner portal's store port (tourism product T5, D-044).

Apart from ``domain/ports.py`` on purpose: the recognition, retrieval and answer layers import those ports,
and nothing they import may reach the portal (business content never enters the evidence corpus or the
answer layer; an import contract checks it).
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol

from eye_of_ra.domain.tenancy import (
    Action,
    AuditRecord,
    BrandedLink,
    Itinerary,
    Member,
    OperatorGrant,
    Organisation,
    Principal,
    Role,
    Status,
    TenantGrant,
    User,
)


class PortalTransaction(Protocol):
    """One transaction of the partner portal's store (tourism product T5). Tenant data is reached only with a
    ``TenantGrant`` this same transaction issued from a membership it found; the store accepts only the grant
    objects it issued (by identity) and re-checks the grant's tenant and permission on every call, so an
    application defect cannot widen it. Development users, the synthetic seed and account status are not
    here: they belong to the command line's own transaction."""

    def authorize(self, principal: Principal, tenant_id: str) -> TenantGrant: ...

    def operator(self, principal: Principal) -> OperatorGrant: ...

    def authenticated_user(self, principal: Principal) -> User: ...

    def memberships_of(self, principal: Principal) -> list[tuple[Organisation, Role]]: ...

    def organisation(self, grant: TenantGrant) -> Organisation: ...

    def update_profile(
        self, grant: TenantGrant, values: dict[str, str], expected_version: int, now: str
    ) -> Organisation: ...

    def members(self, grant: TenantGrant) -> list[Member]: ...

    def set_role(self, grant: TenantGrant, user_id: str, role: Role) -> Member: ...

    def remove_member(self, grant: TenantGrant, user_id: str) -> None: ...

    def itineraries(self, grant: TenantGrant) -> list[Itinerary]: ...

    def itinerary(self, grant: TenantGrant, itinerary_id: str) -> Itinerary: ...

    def save_itinerary(
        self, grant: TenantGrant, itinerary: Itinerary, expected_version: int | None
    ) -> Itinerary: ...

    def delete_itinerary(self, grant: TenantGrant, itinerary_id: str) -> list[str]: ...

    def links(self, grant: TenantGrant) -> list[BrandedLink]: ...

    def save_link(
        self, grant: TenantGrant, link: BrandedLink, expected_version: int | None
    ) -> BrandedLink: ...

    def delete_link(self, grant: TenantGrant, link_id: str) -> None: ...

    def audit(self, grant: TenantGrant, limit: int, before: int | None = None) -> list[AuditRecord]: ...

    def record(
        self,
        grant: TenantGrant,
        action: Action,
        target: tuple[str, str],
        fields: tuple[str, ...],
        now: str,
        value: str | None = None,
    ) -> None: ...

    def all_organisations(self, grant: OperatorGrant) -> list[Organisation]: ...

    def create_organisation(
        self, grant: OperatorGrant, name: str, admin_user_id: str, now: str
    ) -> Organisation: ...

    def enrol(self, grant: OperatorGrant, tenant_id: str, user_id: str, role: Role, now: str) -> Member: ...

    def set_organisation_status(
        self, grant: OperatorGrant, tenant_id: str, status: Status, now: str
    ) -> None: ...


class PortalStore(Protocol):
    """The partner portal's store. A port because the application layer may not import an adapter; its one
    adapter is SQLite (``adapters/portal_store.py``), which the tests run on temporary files."""

    def transaction(self, *, write: bool) -> AbstractContextManager[PortalTransaction]: ...
