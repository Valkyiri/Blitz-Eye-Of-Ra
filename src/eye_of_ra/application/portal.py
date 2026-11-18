"""The partner portal's use cases (tourism product T5, D-044; D-Q42 and D-Q34 OPEN).

Every operation runs in one store transaction: it authenticates the principal (active user, current session
generation), obtains a grant from the caller's membership, checks the role, applies the change and writes its
audit record, all or nothing. A tenant identifier in a request is only a lookup key; the grant is what
authorises. This module never touches recognition, retrieval, the evidence corpus or answers: business
content stays out of them (an import contract checks it).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Final

from eye_of_ra.domain.guest_guides import (
    DEFAULT_ORIGIN,
    DEFAULT_RETENTION_DAYS,
    MAX_FIGURE_ROWS,
    SETTABLE_STATUSES,
    SUPPRESS_BELOW,
    Figures,
    Guide,
    GuideStatus,
    day_of,
    guide_url,
    kept_from,
    loopback_origin,
    report_period,
)
from eye_of_ra.domain.portal_ports import PortalStore
from eye_of_ra.domain.tenancy import (
    AUDIT_PAGE,
    DESCRIPTION_MAX,
    LABEL_MAX,
    MAX_COUNTER,
    NOT_IN_PREVIEW,
    NOTE_MAX,
    TITLE_MAX,
    Action,
    AuditRecord,
    BrandedLink,
    ConflictError,
    InvalidInputError,
    Itinerary,
    Member,
    Organisation,
    Permission,
    Principal,
    Role,
    Status,
    User,
    clean_name,
    clean_slug,
    clean_stops,
    clean_text,
    clean_website,
    new_id,
    require,
)

PROFILE_FIELDS: Final = ("display_name", "description", "website")


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class OrganisationView:
    organisation: Organisation
    role: Role


@dataclass(frozen=True, slots=True)
class MeView:
    user: User
    organisations: tuple[OrganisationView, ...]


def _role(value: object) -> Role:
    try:
        return Role(str(value))
    except ValueError as exc:
        raise InvalidInputError("role", "must be admin, editor or viewer") from exc


def _status(value: object) -> Status:
    try:
        return Status(str(value))
    except ValueError as exc:
        raise InvalidInputError("status", "must be active or suspended") from exc


def _version(value: object, name: str = "expected_version") -> int:
    if type(value) is not int or not 1 <= value <= MAX_COUNTER:
        raise InvalidInputError(name, "must be a positive whole number")
    return value


def _guide_status(value: object) -> GuideStatus:
    try:
        status = GuideStatus(str(value))
    except ValueError as exc:
        raise InvalidInputError("status", "must be preview or disabled") from exc
    if status not in SETTABLE_STATUSES:
        raise InvalidInputError("status", "must be preview or disabled")
    return status


class PortalService:
    """``supported_landmarks`` returns the identities the running service can recognise (its catalogue): a
    curated itinerary may hold only those. ``guest_origin`` is the loopback address guest guides are
    previewed at (tourism product T6; anything else is refused when the service is built), ``kept_days`` how
    long guest figures are kept (D-Q45 OPEN: a provisional development value)."""

    def __init__(
        self,
        store: PortalStore,
        supported_landmarks: Callable[[], frozenset[str]],
        clock: Callable[[], str] = utc_now,
        guest_origin: str = DEFAULT_ORIGIN,
        kept_days: int = DEFAULT_RETENTION_DAYS,
    ) -> None:
        self._store = store
        self._supported = supported_landmarks
        self._clock = clock
        self._origin = loopback_origin(guest_origin)
        kept_from(day_of(clock()), kept_days)  # refuses a period out of range now, not at the first report
        self._kept_days = kept_days

    # ----- the caller ---------------------------------------------------------------------------------

    def authenticate(self, principal: Principal) -> None:
        """Refuses (``UnauthenticatedError``) a principal whose user is unknown, suspended or at another
        session generation. The service's gate calls it before a request's body is read; each operation
        checks again inside its own transaction."""
        with self._store.transaction(write=False) as tx:
            tx.authenticated_user(principal)

    def me(self, principal: Principal) -> MeView:
        with self._store.transaction(write=False) as tx:
            user = tx.authenticated_user(principal)
            views = tuple(OrganisationView(org, role) for org, role in tx.memberships_of(principal))
        return MeView(user=user, organisations=views)

    # ----- the organisation ---------------------------------------------------------------------------

    def organisation(self, principal: Principal, tenant_id: str) -> OrganisationView:
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            return OrganisationView(tx.organisation(grant), grant.role)

    def update_profile(
        self, principal: Principal, tenant_id: str, changes: Mapping[str, object], expected_version: object
    ) -> OrganisationView:
        version = _version(expected_version)
        unknown = set(changes) - set(PROFILE_FIELDS)
        if unknown or not changes:
            raise InvalidInputError("profile", "must change display_name, description or website")
        cleaned: dict[str, str] = {}
        if "display_name" in changes:
            cleaned["display_name"] = clean_name(changes["display_name"])
        if "description" in changes:
            cleaned["description"] = clean_text(
                changes["description"], "description", DESCRIPTION_MAX, required=False
            )
        if "website" in changes:
            cleaned["website"] = clean_website(changes["website"])
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.EDIT_PROFILE)
            current = tx.organisation(grant)
            values = {name: cleaned.get(name, getattr(current, name)) for name in PROFILE_FIELDS}
            changed = tuple(name for name in PROFILE_FIELDS if values[name] != getattr(current, name))
            updated = tx.update_profile(grant, values, version, now)
            tx.record(
                grant,
                Action.PROFILE_UPDATED,
                ("organisation", grant.tenant_id),
                changed,
                now,
            )
            return OrganisationView(updated, grant.role)

    # ----- members ------------------------------------------------------------------------------------

    def members(self, principal: Principal, tenant_id: str) -> list[Member]:
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_MEMBERS)
            return tx.members(grant)

    def set_role(self, principal: Principal, tenant_id: str, user_id: str, role: object) -> Member:
        """Changes a member's role. An organisation cannot add a user: only the platform enrols one
        (``operator_enrol``, review finding M3)."""
        new_role = _role(role)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.MANAGE_MEMBERS)
            member = tx.set_role(grant, user_id, new_role)
            tx.record(grant, Action.MEMBER_ROLE, ("member", member.user_id), ("role",), now, new_role.value)
            return member

    def remove_member(self, principal: Principal, tenant_id: str, user_id: str) -> None:
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.MANAGE_MEMBERS)
            tx.remove_member(grant, user_id)
            tx.record(grant, Action.MEMBER_REMOVED, ("member", user_id), ("role",), now)

    # ----- curated itineraries ------------------------------------------------------------------------

    def itineraries(self, principal: Principal, tenant_id: str) -> list[Itinerary]:
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_CONTENT)
            return tx.itineraries(grant)

    def itinerary(self, principal: Principal, tenant_id: str, itinerary_id: str) -> Itinerary:
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_CONTENT)
            return tx.itinerary(grant, itinerary_id)

    def _itinerary_fields(
        self, title: object, note: object, stops: object
    ) -> tuple[str, str, tuple[str, ...]]:
        return (
            clean_name(clean_text(title, "title", TITLE_MAX, required=True), "title"),
            clean_text(note, "note", NOTE_MAX, required=False),
            clean_stops(stops, self._supported()),
        )

    def create_itinerary(
        self, principal: Principal, tenant_id: str, title: object, note: object, stops: object
    ) -> Itinerary:
        clean_title, clean_note, clean_list = self._itinerary_fields(title, note, stops)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.EDIT_CONTENT)
            draft = Itinerary(
                tenant_id=grant.tenant_id,
                itinerary_id=new_id("iti"),
                title=clean_title,
                note=clean_note,
                stops=clean_list,
                version=1,
                updated_at=now,
                updated_by=grant.user_id,
            )
            saved = tx.save_itinerary(grant, draft, None)
            fields = ("title", "note", "stops")
            tx.record(
                grant,
                Action.ITINERARY_CREATED,
                ("itinerary", saved.itinerary_id),
                fields,
                now,
            )
            return saved

    def update_itinerary(
        self,
        principal: Principal,
        tenant_id: str,
        itinerary_id: str,
        title: object,
        note: object,
        stops: object,
        expected_version: object,
    ) -> Itinerary:
        version = _version(expected_version)
        clean_title, clean_note, clean_list = self._itinerary_fields(title, note, stops)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.EDIT_CONTENT)
            current = tx.itinerary(grant, itinerary_id)
            changed = tuple(
                name
                for name, value in (("title", clean_title), ("note", clean_note), ("stops", clean_list))
                if getattr(current, name) != value
            )
            draft = replace(
                current,
                title=clean_title,
                note=clean_note,
                stops=clean_list,
                updated_at=now,
                updated_by=grant.user_id,
            )
            saved = tx.save_itinerary(grant, draft, version)
            tx.record(grant, Action.ITINERARY_UPDATED, ("itinerary", itinerary_id), changed, now)
            return saved

    def delete_itinerary(self, principal: Principal, tenant_id: str, itinerary_id: str) -> None:
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.EDIT_CONTENT)
            detached = tx.delete_itinerary(grant, itinerary_id)
            tx.record(grant, Action.ITINERARY_DELETED, ("itinerary", itinerary_id), (), now)
            for link_id in detached:
                tx.record(grant, Action.LINK_UPDATED, ("link", link_id), ("itinerary_id",), now)

    # ----- branded links ------------------------------------------------------------------------------

    def links(self, principal: Principal, tenant_id: str) -> list[BrandedLink]:
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_CONTENT)
            return tx.links(grant)

    @staticmethod
    def _link_fields(slug: object, label: object, itinerary_id: object) -> tuple[str, str, str | None]:
        if itinerary_id is not None and not isinstance(itinerary_id, str):
            raise InvalidInputError("itinerary_id", "must be an itinerary identifier or null")
        clean_label = clean_name(clean_text(label, "label", LABEL_MAX, required=True), "label")
        return clean_slug(slug), clean_label, itinerary_id

    def create_link(
        self, principal: Principal, tenant_id: str, slug: object, label: object, itinerary_id: object
    ) -> BrandedLink:
        clean_slug_value, clean_label, target = self._link_fields(slug, label, itinerary_id)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.EDIT_CONTENT)
            draft = BrandedLink(
                tenant_id=grant.tenant_id,
                link_id=new_id("lnk"),
                slug=clean_slug_value,
                label=clean_label,
                itinerary_id=target,
                version=1,
                updated_at=now,
            )
            saved = tx.save_link(grant, draft, None)
            fields = ("slug", "label", "itinerary_id")
            tx.record(grant, Action.LINK_CREATED, ("link", saved.link_id), fields, now)
            return saved

    def update_link(
        self,
        principal: Principal,
        tenant_id: str,
        link_id: str,
        slug: object,
        label: object,
        itinerary_id: object,
        expected_version: object,
    ) -> BrandedLink:
        version = _version(expected_version)
        clean_slug_value, clean_label, target = self._link_fields(slug, label, itinerary_id)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.EDIT_CONTENT)
            current = next((link for link in tx.links(grant) if link.link_id == link_id), None)
            draft = BrandedLink(
                tenant_id=grant.tenant_id,
                link_id=link_id,
                slug=clean_slug_value,
                label=clean_label,
                itinerary_id=target,
                version=version,
                updated_at=now,
            )
            saved = tx.save_link(grant, draft, version)
            changed = tuple(
                name
                for name in ("slug", "label", "itinerary_id")
                if current is None or getattr(current, name) != getattr(saved, name)
            )
            tx.record(grant, Action.LINK_UPDATED, ("link", link_id), changed, now)
            return saved

    def delete_link(self, principal: Principal, tenant_id: str, link_id: str) -> None:
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.EDIT_CONTENT)
            guided = tx.delete_link(grant, link_id)
            # a guide deleted with its link is recorded with it (tourism product T6, review F3)
            fields = ("guide_status",) if guided else ()
            tx.record(grant, Action.LINK_DELETED, ("link", link_id), fields, now)

    # ----- guest guides (tourism product T6) -----------------------------------------------------------

    def guides(self, principal: Principal, tenant_id: str) -> list[Guide]:
        """Each branded link's guide: draft, in the preview, changed since its approval, or withdrawn."""
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_CONTENT)
            return tx.guides(grant)

    def set_guide(
        self,
        principal: Principal,
        tenant_id: str,
        link_id: str,
        status: object,
        link_version: object = None,
        itinerary_version: object = None,
    ) -> Guide:
        """An administrator approves a link's guide for the local preview, at the link and itinerary versions
        they saw, or withdraws it. Audited. Nothing is published: the preview is on this machine only."""
        wanted = _guide_status(status)
        link_at = None if link_version is None else _version(link_version, "link_version")
        itinerary_at = None if itinerary_version is None else _version(itinerary_version, "itinerary_version")
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.MANAGE_GUIDES)
            guide = tx.set_guide(grant, link_id, wanted, link_at, itinerary_at, now)
            action = Action.GUIDE_APPROVED if wanted is GuideStatus.PREVIEW else Action.GUIDE_WITHDRAWN
            tx.record(grant, action, ("link", guide.link_id), ("guide_status",), now)
            return guide

    def guest_address(self, guide: Guide) -> str | None:
        """The local preview address of a guide that has a code (it was approved once), else ``None``."""
        return None if guide.code is None else guide_url(self._origin, guide.code)

    def guide_address(self, principal: Principal, tenant_id: str, link_id: str) -> str:
        """The local preview address of a guide guests can open now: what its QR code holds."""
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_CONTENT)
            guide = tx.guide(grant, link_id)
        if guide.status is not GuideStatus.PREVIEW or guide.code is None:
            raise ConflictError(NOT_IN_PREVIEW)
        return guide_url(self._origin, guide.code)

    def figures(
        self, principal: Principal, tenant_id: str, start: object = None, end: object = None
    ) -> Figures:
        """The organisation's own guest figures between two days: each at least ``SUPPRESS_BELOW``, synthetic
        or from the local preview, never a count of people. Expired figures are deleted first."""
        today = day_of(self._clock())
        first, last = report_period(start, end, today, self._kept_days)
        with self._store.transaction(write=True) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_FIGURES)
            found = tx.figures(grant, first, last, today, self._kept_days)
        shown = tuple(item for item in found if item.count >= SUPPRESS_BELOW)
        return Figures(
            start=first,
            end=last,
            kept_days=self._kept_days,
            figures=shown[:MAX_FIGURE_ROWS],
            complete=len(shown) <= MAX_FIGURE_ROWS,
        )

    # ----- audit --------------------------------------------------------------------------------------

    def audit(
        self, principal: Principal, tenant_id: str, limit: int = AUDIT_PAGE, before: object = None
    ) -> list[AuditRecord]:
        """The organisation's latest records, or the page before record number ``before``."""
        page_before = None if before is None else _version(before, "before")
        with self._store.transaction(write=False) as tx:
            grant = tx.authorize(principal, tenant_id)
            require(grant, Permission.VIEW_AUDIT)
            return tx.audit(grant, limit, page_before)

    # ----- platform operator --------------------------------------------------------------------------

    def operator_organisations(self, principal: Principal) -> list[Organisation]:
        with self._store.transaction(write=False) as tx:
            grant = tx.operator(principal)
            return tx.all_organisations(grant)

    def operator_create_organisation(
        self, principal: Principal, name: object, admin_user_id: str
    ) -> Organisation:
        clean = clean_name(name)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.operator(principal)
            return tx.create_organisation(grant, clean, admin_user_id, now)

    def operator_enrol(self, principal: Principal, tenant_id: str, user_id: str, role: object) -> Member:
        """The platform adds an existing development user to an organisation with a role (the stand-in for
        onboarding, D-Q42). No invitation and no message; the organisation's audit log records it."""
        new_role = _role(role)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.operator(principal)
            return tx.enrol(grant, tenant_id, user_id, new_role, now)

    def operator_set_status(self, principal: Principal, tenant_id: str, status: object) -> None:
        new_status = _status(status)
        now = self._clock()
        with self._store.transaction(write=True) as tx:
            grant = tx.operator(principal)
            tx.set_organisation_status(grant, tenant_id, new_status, now)
