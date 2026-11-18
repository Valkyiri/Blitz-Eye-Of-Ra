"""Organisations, members, roles and business content of the partner portal (tourism product T5, D-044).

Engineering foundation on synthetic data only: the tenancy model (D-Q42) and production authentication
(D-Q34) are OPEN; this module encodes the provisional assumptions the owner authorised for development.

- **Tenants.** Every organisation has an immutable, random identifier (``org_<16 hex>``). Everything an
  organisation owns (members, curated itineraries, branded links, audit records) carries that identifier, and
  the store refuses a reference to another tenant's object.
- **Membership is the only way in.** A user reaches a tenant's data only through an explicit membership with
  a role. Nothing is inferred from a name, a domain or an e-mail address, and a tenant identifier sent by a
  client is only a lookup key: the grant comes from the membership the store finds for the authenticated user.
  Only the platform enrols a user in an organisation (review finding M3): an organisation's administrators
  change roles and remove members, but cannot add a user who is not already a member.
- **Roles** (conservative development roles; no final company matrix is approved): ``admin`` manages the
  profile, the members' roles and the audit log; ``editor`` edits business content; ``viewer`` reads. A
  platform **operator** creates organisations, enrols users in them, suspends or reactivates them, and sees
  their names and statuses only: without a membership, an operator reads no tenant's content, and an
  operator account can never be a member. There is no superuser.
- **Business content is labelled and kept apart.** A curated itinerary's note is business-written text: it is
  never a cited source, never enters the evidence corpus and never reaches the answer layer (PRODUCT_SPEC.md
  T5; an architecture contract checks the imports).
- **Fail closed.** An unknown, foreign or malformed identifier is "not found", exactly like a missing one, so
  that errors do not tell one tenant what another holds.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final
from urllib.parse import urlsplit

from eye_of_ra.domain.errors import DomainError

TENANT_ID: Final = re.compile(r"org_[0-9a-f]{16}")
USER_ID: Final = re.compile(r"usr_[0-9a-f]{16}")
ITINERARY_ID: Final = re.compile(r"iti_[0-9a-f]{16}")
LINK_ID: Final = re.compile(r"lnk_[0-9a-f]{16}")
LANDMARK_ID: Final = re.compile(r"lm_[a-z0-9_]{1,80}")
SLUG: Final = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")

NAME_MAX: Final = 80
DESCRIPTION_MAX: Final = 500
WEBSITE_MAX: Final = 200
TITLE_MAX: Final = 80
NOTE_MAX: Final = 500
LABEL_MAX: Final = 80
MAX_STOPS: Final = 20
MAX_ITINERARIES: Final = 100
MAX_LINKS: Final = 100
MAX_MEMBERS: Final = 200
AUDIT_PAGE: Final = 100
_FORBIDDEN_CHARACTERS: Final = frozenset(
    chr(code) for code in (*range(0x202A, 0x202F), *range(0x2066, 0x206A), 0x200E, 0x200F, 0x061C)
)
_INVISIBLE_CATEGORIES: Final = frozenset({"Cf", "Cn", "Co", "Cs", "Zl", "Zp"})
"""Format, unassigned, private-use and surrogate code points and line or paragraph separators: invisible or
meaningless in a name, and the material of look-alike names (review finding M3)."""
_JOINERS: Final = frozenset({chr(0x200C), chr(0x200D)})
"""Zero-width non-joiner and joiner: needed in some scripts' running text, allowed in multi-line text only."""
_DEFAULT_IGNORABLE: Final = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)
"""Unicode's default-ignorable code points (DerivedCoreProperties): drawn as nothing, so a name holding one
looks like a name without it (post-fix review, residue of finding M3)."""
_BLANK_LOOKING: Final = frozenset({chr(0x2800), chr(0x16FE4), chr(0x1D159)})
"""Characters that are visible but drawn blank (the Braille blank, the Khitan filler, a null notehead),
which a name could use to pass for another. Letters that look alike in different scripts are not refused:
the page shows each organisation's identifier beside its name."""
MAX_COUNTER: Final = 2**31 - 1
"""The largest version or audit number a request may name: larger values are refused, never handed to the
database (post-fix review N2)."""


class Role(StrEnum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class Permission(StrEnum):
    VIEW_ORGANISATION = "view_organisation"
    EDIT_PROFILE = "edit_profile"
    VIEW_MEMBERS = "view_members"
    MANAGE_MEMBERS = "manage_members"
    VIEW_CONTENT = "view_content"
    EDIT_CONTENT = "edit_content"
    VIEW_AUDIT = "view_audit"
    MANAGE_GUIDES = "manage_guides"
    """Approve a guest guide for the local preview, or withdraw it (tourism product T6). Not publication:
    no permission publishes anything (D-045)."""
    VIEW_FIGURES = "view_figures"
    """Read the organisation's own guest figures, aggregated and suppressed below 10 (T6)."""


ROLE_PERMISSIONS: Final[Mapping[Role, frozenset[Permission]]] = {
    Role.ADMIN: frozenset(Permission),
    Role.EDITOR: frozenset(
        {
            Permission.VIEW_ORGANISATION,
            Permission.VIEW_MEMBERS,
            Permission.VIEW_CONTENT,
            Permission.EDIT_CONTENT,
            Permission.VIEW_FIGURES,
        }
    ),
    Role.VIEWER: frozenset({Permission.VIEW_ORGANISATION, Permission.VIEW_CONTENT}),
}
"""The development role matrix. A permission not listed is refused. T6: an editor writes a guide's link and
itinerary but cannot show them to guests; only an administrator approves a guide for the preview."""


class Status(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class Action(StrEnum):
    """What an audit record says happened. Every change to an organisation or its business content is one."""

    ORGANISATION_CREATED = "organisation.created"
    ORGANISATION_STATUS = "organisation.status_changed"
    PROFILE_UPDATED = "profile.updated"
    MEMBER_ADDED = "member.added"
    MEMBER_ROLE = "member.role_changed"
    MEMBER_REMOVED = "member.removed"
    ITINERARY_CREATED = "itinerary.created"
    ITINERARY_UPDATED = "itinerary.updated"
    ITINERARY_DELETED = "itinerary.deleted"
    LINK_CREATED = "link.created"
    LINK_UPDATED = "link.updated"
    LINK_DELETED = "link.deleted"
    MEMBER_ACCOUNT = "member.account_status_changed"
    """A member's account was suspended or reactivated on the platform's command line (review finding L4)."""
    GUIDE_APPROVED = "guide.preview_approved"
    """An administrator approved a branded link's guest guide for the local preview (T6)."""
    GUIDE_WITHDRAWN = "guide.withdrawn"
    """An administrator withdrew a guest guide: guests see nothing of it (T6)."""


AUDIT_VALUES: Final = frozenset({*(role.value for role in Role), *(status.value for status in Status)})
"""The only values an audit record may carry: roles and statuses, never business content."""

AUDIT_FIELDS: Final = frozenset(
    {
        "display_name",
        "description",
        "website",
        "role",
        "status",
        "title",
        "note",
        "stops",
        "slug",
        "label",
        "itinerary_id",
        "guide_status",
    }
)
"""The only field names an audit record may list."""

MEMBER_ACTIONS: Final[Mapping[Action, Permission]] = {
    Action.PROFILE_UPDATED: Permission.EDIT_PROFILE,
    Action.MEMBER_ROLE: Permission.MANAGE_MEMBERS,
    Action.MEMBER_REMOVED: Permission.MANAGE_MEMBERS,
    Action.ITINERARY_CREATED: Permission.EDIT_CONTENT,
    Action.ITINERARY_UPDATED: Permission.EDIT_CONTENT,
    Action.ITINERARY_DELETED: Permission.EDIT_CONTENT,
    Action.LINK_CREATED: Permission.EDIT_CONTENT,
    Action.LINK_UPDATED: Permission.EDIT_CONTENT,
    Action.LINK_DELETED: Permission.EDIT_CONTENT,
    Action.GUIDE_APPROVED: Permission.MANAGE_GUIDES,
    Action.GUIDE_WITHDRAWN: Permission.MANAGE_GUIDES,
}
"""What a member's grant may record, and the permission each needs (post-fix review N5). Creation,
enrolment and status changes are recorded by the platform's own operations only."""

ACTION_OBJECTS: Final[Mapping[Action, str]] = {
    Action.ORGANISATION_CREATED: "organisation",
    Action.ORGANISATION_STATUS: "organisation",
    Action.PROFILE_UPDATED: "organisation",
    Action.MEMBER_ADDED: "member",
    Action.MEMBER_ROLE: "member",
    Action.MEMBER_REMOVED: "member",
    Action.MEMBER_ACCOUNT: "member",
    Action.ITINERARY_CREATED: "itinerary",
    Action.ITINERARY_UPDATED: "itinerary",
    Action.ITINERARY_DELETED: "itinerary",
    Action.LINK_CREATED: "link",
    Action.LINK_UPDATED: "link",
    Action.LINK_DELETED: "link",
    Action.GUIDE_APPROVED: "link",
    Action.GUIDE_WITHDRAWN: "link",
}
"""The kind of object each action is about; an organisation record names the organisation it is in."""

ACTION_VALUES: Final[Mapping[Action, frozenset[str]]] = {
    Action.MEMBER_ADDED: frozenset(role.value for role in Role),
    Action.MEMBER_ROLE: frozenset(role.value for role in Role),
    Action.ORGANISATION_STATUS: frozenset(status.value for status in Status),
    Action.MEMBER_ACCOUNT: frozenset(status.value for status in Status),
}
"""The values an action's record may carry; every other action carries none."""


# ----- errors: each maps to one fixed API error, never to client input --------------------------------


class PortalError(DomainError):
    """A portal request that cannot be granted."""


class UnauthenticatedError(PortalError):
    """No valid identity: no token, a malformed, forged, expired or replaced one, or a suspended user."""


class NotFoundError(PortalError):
    """Missing, foreign or malformed: the caller cannot tell which."""


class ForbiddenError(PortalError):
    """A member whose role does not allow the action."""


class OrganisationSuspendedError(PortalError):
    """The member's organisation is suspended: its data is closed until an operator reactivates it."""


class ConflictError(PortalError):
    """The request is valid but cannot be applied now (``kind`` says why, from a fixed list)."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


EDIT_CONFLICT: Final = "edited_since"
LAST_ADMIN: Final = "last_admin"
SLUG_TAKEN: Final = "slug_taken"
LIMIT_REACHED: Final = "limit_reached"
ALREADY_MEMBER: Final = "already_member"
NO_ITINERARY: Final = "no_itinerary"
"""A guide is approved only for a link that opens an itinerary (T6)."""
NOT_APPROVED: Final = "not_approved"
"""Only a guide that was approved can be withdrawn (T6)."""
NOT_IN_PREVIEW: Final = "not_in_preview"
"""A QR code is made only for a guide that guests can open now (T6)."""
GUIDE_EXISTS: Final = "guide_exists"
"""A link whose guide was approved is deleted only by an administrator: deleting it ends the guide's code and
deletes its figures (T6 review F3)."""
CONFLICT_KINDS: Final = frozenset(
    {
        EDIT_CONFLICT,
        LAST_ADMIN,
        SLUG_TAKEN,
        LIMIT_REACHED,
        ALREADY_MEMBER,
        NO_ITINERARY,
        NOT_APPROVED,
        NOT_IN_PREVIEW,
        GUIDE_EXISTS,
    }
)


class InvalidInputError(PortalError):
    """A field that breaks a rule; ``field`` names it (from the request model, never the value)."""

    def __init__(self, field_name: str, rule: str) -> None:
        super().__init__(f"{field_name}: {rule}")
        self.field = field_name
        self.rule = rule


# ----- values --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Principal:
    """Who a verified token says is calling, and the session generation it was issued for. It grants nothing
    by itself: the user's status and session generation, and every membership, are read from the store."""

    user_id: str
    session_version: int


@dataclass(frozen=True, slots=True)
class User:
    user_id: str
    display_name: str
    status: Status
    session_version: int
    is_operator: bool


@dataclass(frozen=True, slots=True)
class Organisation:
    tenant_id: str
    display_name: str
    description: str
    website: str
    status: Status
    version: int
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class Member:
    tenant_id: str
    user_id: str
    display_name: str
    role: Role
    created_at: str
    active: bool = True
    """Whether the member's account is active; a suspended administrator does not count as one."""


@dataclass(frozen=True, slots=True)
class Itinerary:
    """A curated, ordered list of supported landmarks with a business-written note. Draft only in T5: it is
    shown to guests through T6's distribution, which does not exist yet."""

    tenant_id: str
    itinerary_id: str
    title: str
    note: str
    stops: tuple[str, ...]
    version: int
    updated_at: str
    updated_by: str


@dataclass(frozen=True, slots=True)
class BrandedLink:
    """A branded link's settings: a slug, a label and the itinerary it would open. Draft only in T5: no public
    address answers it until T6 distributes links."""

    tenant_id: str
    link_id: str
    slug: str
    label: str
    itinerary_id: str | None
    version: int
    updated_at: str


@dataclass(frozen=True, slots=True)
class AuditRecord:
    """One change: when, by whom, what and which fields. Field names only: business content is never copied
    here. ``seq`` numbers the organisation's own records from 1 (never a counter shared between tenants,
    review finding M1); ``actor_user_id`` is ``None`` for the platform's command line; ``value`` is the new
    role or status of a membership, account or organisation change, from a closed vocabulary, and ``None``
    otherwise."""

    seq: int
    tenant_id: str
    at: str
    actor_user_id: str | None
    action: str
    object_type: str
    object_id: str
    fields: tuple[str, ...]
    value: str | None = None


@dataclass(frozen=True, slots=True)
class TenantGrant:
    """Access to one tenant for one user, issued by the store inside one transaction from the membership it
    found. The store accepts only the very grant objects it issued in that transaction (by identity): a grant
    built by hand, a modified copy (``dataclasses.replace``) or one carried into another transaction is
    refused (review finding M2)."""

    tenant_id: str
    user_id: str
    role: Role

    def allows(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]


@dataclass(frozen=True, slots=True)
class OperatorGrant:
    """A platform operator's authority, issued and checked like a ``TenantGrant``: organisation metadata and
    enrolment only."""

    user_id: str


# ----- rules ---------------------------------------------------------------------------------------------


def new_id(prefix: str) -> str:
    """A random, non-sequential identifier: identifiers cannot be guessed or counted."""
    return f"{prefix}_{secrets.token_hex(8)}"


def require(grant: TenantGrant, permission: Permission) -> None:
    if not grant.allows(permission):
        raise ForbiddenError(permission.value)


def is_id(pattern: re.Pattern[str], value: object) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def clean_text(value: object, field_name: str, maximum: int, *, required: bool, joiners: bool = True) -> str:
    """Plain text as a person would type it: NFC, no control, direction-override or invisible characters
    (format, unassigned, private-use, surrogate, line and paragraph separators; the zero-width joiner and
    non-joiner only when ``joiners``), trimmed, at most ``maximum`` characters. It is shown as text only,
    wherever it is shown."""
    if not isinstance(value, str):
        raise InvalidInputError(field_name, "must be text")
    text = unicodedata.normalize("NFC", value).strip()
    if any(unicodedata.category(char) == "Cc" and char != "\n" for char in text):
        raise InvalidInputError(field_name, "contains a control character")
    if any(char in _FORBIDDEN_CHARACTERS for char in text):
        raise InvalidInputError(field_name, "contains a direction control")
    if any(
        unicodedata.category(char) in _INVISIBLE_CATEGORIES and not (joiners and char in _JOINERS)
        for char in text
    ):
        raise InvalidInputError(field_name, "contains an invisible character")
    if required and not text:
        raise InvalidInputError(field_name, "is required")
    if len(text) > maximum:
        raise InvalidInputError(field_name, f"is longer than {maximum} characters")
    return text


def clean_name(value: object, field_name: str = "display_name") -> str:
    """One visible line: no joiner, default-ignorable or blank-looking character, no space but the ordinary
    one and never two in a row, so that two names that look alike differ in visible characters. Names are
    not unique across organisations (a uniqueness check would tell one tenant what another is called); the
    page shows each organisation's identifier beside its name."""
    name = clean_text(value, field_name, NAME_MAX, required=True, joiners=False)
    if "\n" in name:
        raise InvalidInputError(field_name, "must be one line")
    for char in name:
        code = ord(char)
        if char in _BLANK_LOOKING or any(low <= code <= high for low, high in _DEFAULT_IGNORABLE):
            raise InvalidInputError(field_name, "contains an invisible character")
        if unicodedata.category(char) == "Zs" and char != " ":
            raise InvalidInputError(field_name, "contains a space other than the ordinary one")
    if "  " in name:
        raise InvalidInputError(field_name, "contains two spaces in a row")
    return name


def clean_website(value: object) -> str:
    """Empty, or an https address without credentials, of at most ``WEBSITE_MAX`` characters."""
    text = clean_text(value, "website", WEBSITE_MAX, required=False)
    if not text:
        return ""
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise InvalidInputError("website", "is not an address") from exc
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or " " in text:
        raise InvalidInputError("website", "must be an https address")
    return text


def clean_stops(value: object, supported: Collection[str]) -> tuple[str, ...]:
    """1 to ``MAX_STOPS`` distinct landmarks the running service can recognise, in the curator's order."""
    if not isinstance(value, list | tuple):
        raise InvalidInputError("stops", "must be a list")
    stops = tuple(value)
    if not 1 <= len(stops) <= MAX_STOPS:
        raise InvalidInputError("stops", f"must hold 1 to {MAX_STOPS} landmarks")
    if not all(is_id(LANDMARK_ID, stop) for stop in stops):
        raise InvalidInputError("stops", "must be landmark identifiers")
    if len(set(stops)) != len(stops):
        raise InvalidInputError("stops", "must not repeat a landmark")
    if not set(stops) <= set(supported):
        raise InvalidInputError("stops", "must be landmarks this service can recognise")
    return stops


def clean_slug(value: object) -> str:
    if not isinstance(value, str) or SLUG.fullmatch(value) is None:
        raise InvalidInputError("slug", "must be 1 to 40 lower-case letters, digits or inner hyphens")
    return value


def ensure_admin_remains(members: Sequence[Member], user_id: str, new_role: Role | None) -> None:
    """Refuses a change that would leave the organisation without an active administrator (removal or
    demotion of the last one). A suspended administrator does not count (review finding L3)."""
    admins = {member.user_id for member in members if member.role is Role.ADMIN and member.active}
    if user_id in admins and len(admins) == 1 and new_role is not Role.ADMIN:
        raise ConflictError(LAST_ADMIN)
