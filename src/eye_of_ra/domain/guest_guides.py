"""Guest guides and their privacy-safe figures (tourism product T6, D-045 Proposed; D-Q45, D-Q42, D-Q34 and
D-Q43 OPEN).

Restricted synthetic and offline development, on the T5 tenancy (``tenancy.py``):

- **A guest guide is a branded link** (T5) that an organisation's administrator has approved for the local
  preview. The link names a curated itinerary; the guide shows its stops, the organisation's name and its own
  words, labelled as business-written. Nothing in a guide is a cited source, a historical fact, a route or
  visiting information.
- **Configuration and visibility are separate decisions.** An editor writes the link and the itinerary; only
  an administrator approves what guests may see, and the approval names the versions it saw. Any later edit
  of the link or its itinerary takes the guide out of the preview until an administrator approves it again;
  a withdrawn guide, or a suspended organisation, shows guests nothing. **Publication does not exist**: there
  is no public address, no publishing permission and no state beyond the local preview (D-Q45, D-Q44).
- **The code is not a credential.** A guide is reached by a random code of 128 bits (26 lower-case base32
  characters): no tenant, link, user or database identifier and no secret is in it, and it grants nothing but
  the guide's public view. Guessing one is not practical; what keeps a draft from guests is its state, not the
  code.
- **Figures are counts, not people.** A guest's page sends an event only after the guest agreed to counting:
  the guide was opened, or one of its places was opened. The store keeps one number per guide, day, event,
  place and origin, with the day it must be deleted, and nothing else: no photograph, question, location,
  address, device identifier, cookie or time of day. Reports cover days that have ended only (so that
  reading them again and again does not tell when events arrive), a figure below ``SUPPRESS_BELOW`` is never
  shown, and figures older than the retention period are deleted. Every figure of T6 is synthetic or comes
  from the local preview: none describes a tourist.
- **What suppression does not do** (T6 review F1; D-Q45). A report never shows a figure below 10, and
  nothing in a report tells such a figure from none. But anyone with a guide's code can send events, so a
  member who sends events to a guide and compares the reports can work out a small figure of that guide.
  Resisting that needs events from verified guests only, or noise added before suppression: a decision for
  D-Q45, not made here.
"""

from __future__ import annotations

import base64
import re
import secrets
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Final
from urllib.parse import urlsplit

from eye_of_ra.domain.tenancy import InvalidInputError, PortalError

CODE: Final = re.compile(r"[a-z2-7]{26}")
"""A guide's code: 128 random bits in lower-case base32, without padding."""
EVENT_KEY: Final = re.compile(r"[A-Za-z0-9_-]{22}")
"""An event's own random key (128 bits in base64url): the same key is counted once."""
DAY: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

SUPPRESS_BELOW: Final = 10
"""PRODUCT_SPEC.md T6 ("counts below 10 are suppressed"): no figure smaller than this is ever shown."""
DEFAULT_RETENTION_DAYS: Final = 90
"""A provisional development value: D-Q45 fixes the retention limit after a legal review."""
MIN_RETENTION_DAYS: Final = 2
"""Reports cover days that have ended: a shorter retention would keep no day that a report can show."""
MAX_RETENTION_DAYS: Final = 366
REPORT_MAX_DAYS: Final = 92
"""The longest period one report covers."""
DEFAULT_REPORT_DAYS: Final = 28
MAX_DAILY_COUNT: Final = 100_000
"""The most one figure may reach in a day: beyond it, events are not counted (a bound on inflation)."""
MAX_FIGURE_ROWS: Final = 2000
"""The most figures one report returns (a bounded query); a longer report says it is incomplete."""
GUIDE_PATH: Final = "/guide"
DEFAULT_ORIGIN: Final = "http://127.0.0.1:8000"
LOOPBACK_HOSTS: Final = frozenset({"127.0.0.1", "localhost", "::1"})


class GuideStatus(StrEnum):
    """What a guide is to guests. ``draft``: never approved; ``preview``: approved and unchanged since, shown
    on the local preview; ``changed``: edited since its approval, shown to nobody until approved again;
    ``disabled``: withdrawn by an administrator."""

    DRAFT = "draft"
    PREVIEW = "preview"
    CHANGED = "changed"
    DISABLED = "disabled"


SETTABLE_STATUSES: Final = frozenset({GuideStatus.PREVIEW, GuideStatus.DISABLED})
"""What an administrator may ask for; ``draft`` and ``changed`` follow from the edits."""


class GuestEvent(StrEnum):
    OPENED = "opened"
    """The guest's page opened the guide (once per opening of the page)."""
    LANDMARK_VIEWED = "landmark_viewed"
    """The guest opened the details of one of the guide's places (once per place and opening)."""


class CountSource(StrEnum):
    SYNTHETIC = "synthetic"
    """Made up by ``eye-of-ra portal-seed-guest-counts``."""
    LOCAL_PREVIEW = "local_preview"
    """Counted from the guide page on this machine during development: not a tourist."""


class GuideUnavailableError(PortalError):
    """A guide exists but is not shown now: withdrawn, changed since its approval, or its organisation
    suspended. Guests are not told which."""


# ----- values --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Guide:
    """What the organisation sees of one branded link's guest guide."""

    tenant_id: str
    link_id: str
    status: GuideStatus
    code: str | None
    approved_at: str | None
    approved_by: str | None
    approved_link_version: int | None
    approved_itinerary_version: int | None
    version: int
    """0 before the first approval; then counts the administrator's decisions."""


@dataclass(frozen=True, slots=True)
class GuestGuide:
    """What a guest sees: the organisation's name and words (business-written) and the places, by id."""

    partner_name: str
    label: str
    title: str
    note: str
    stops: tuple[str, ...]
    limit_key: str = field(repr=False, compare=False)
    """Not shown to the guest: an opaque key of the guide's organisation, made with a random key drawn anew
    in every process, used only for the in-memory per-minute limit of all that organisation's guides (T6
    final review F2). It cannot be turned back into an identifier or linked across restarts, and it is never
    sent. Required: a store that did not fill it would put every organisation on one limit (post-fix review
    C-6)."""


@dataclass(frozen=True, slots=True)
class Figure:
    """One count of the organisation's own figures: at least ``SUPPRESS_BELOW``, or it is not shown."""

    day: str
    link_id: str
    event: GuestEvent
    landmark_id: str | None
    source: CountSource
    count: int


@dataclass(frozen=True, slots=True)
class QrCode:
    """A QR code as its module matrix (``1`` is dark), without the quiet zone of 4 modules around it."""

    text: str
    version: int
    error_level: str
    modules: tuple[str, ...]

    @property
    def size(self) -> int:
        return len(self.modules)


@dataclass(frozen=True, slots=True)
class Figures:
    start: str
    end: str
    kept_days: int
    figures: tuple[Figure, ...]
    complete: bool = True
    """False when the period held more than ``MAX_FIGURE_ROWS`` figures: only the first are returned."""

    @property
    def shown_openings(self) -> int:
        """The sum of the openings shown: figures below the threshold are not in it, so no hidden figure can
        be worked out from a report (a member who also sends events can; see the module's notes)."""
        return sum(item.count for item in self.figures if item.event is GuestEvent.OPENED)

    @property
    def guides_with_shown_openings(self) -> int:
        return len({item.link_id for item in self.figures if item.event is GuestEvent.OPENED})


# ----- rules ---------------------------------------------------------------------------------------------


def new_code() -> str:
    return base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=").lower()


def is_code(value: object) -> bool:
    return isinstance(value, str) and CODE.fullmatch(value) is not None


def loopback_origin(origin: str) -> str:
    """``http://<loopback name>:<port>``, nothing else: a guide's address never names another machine, a path,
    a query or credentials (T6: previews are local only). Raises ``ValueError``."""
    try:
        parts = urlsplit(origin)
        port = parts.port
    except ValueError as exc:
        raise ValueError("the guide origin is not an address") from exc
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "http"
        or host not in LOOPBACK_HOSTS
        or port is None
        or not 1 <= port <= 65535  # noqa: PLR2004 - the range of TCP ports
        or parts.username is not None
        or parts.password is not None
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        raise ValueError("the guide origin must be http://<loopback address>:<port>")
    shown = f"[{host}]" if ":" in host else host
    return f"http://{shown}:{port}"


def guide_url(origin: str, code: str) -> str:
    """The guide's local preview address, the only text a guide's QR code holds."""
    if not is_code(code):
        raise ValueError("not a guide code")
    return f"{loopback_origin(origin)}{GUIDE_PATH}?x={code}"


def day_of(timestamp: str) -> str:
    """The UTC day of an ``YYYY-MM-DDThh:mm:ssZ`` timestamp."""
    day = timestamp[:10]
    _parse_day(day, "day")
    return day


def _parse_day(value: object, field_name: str) -> date:
    if not isinstance(value, str) or DAY.fullmatch(value) is None:
        raise InvalidInputError(field_name, "must be a day written YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise InvalidInputError(field_name, "must be a day of the calendar") from exc


def _retention(kept_days: int) -> int:
    if not MIN_RETENTION_DAYS <= kept_days <= MAX_RETENTION_DAYS:
        raise ValueError("the retention period is out of range")
    return kept_days


def kept_from(today: str, kept_days: int) -> str:
    """The earliest day whose figures are kept: today and the ``kept_days - 1`` days before it."""
    return (_parse_day(today, "today") - timedelta(days=_retention(kept_days) - 1)).isoformat()


def kept_until(day: str, kept_days: int) -> str:
    """The last day a figure of ``day`` is kept, fixed when it is written: a longer retention set later does
    not bring back what a shorter one deleted, and a shorter one deletes it sooner (T6 review F2)."""
    return (_parse_day(day, "day") + timedelta(days=_retention(kept_days) - 1)).isoformat()


def report_period(start: object, end: object, today: str, kept_days: int) -> tuple[str, str]:
    """The days one report covers: days that have ended only, so that a report read again and again does not
    tell when events arrive (T6 review F1). Both bounds or neither (then the last ``DEFAULT_REPORT_DAYS``
    ended days that are kept); each a real day, ``start <= end <= yesterday``, no earlier than the retention
    period keeps, and at most ``REPORT_MAX_DAYS`` days long."""
    first_kept = date.fromisoformat(kept_from(today, kept_days))
    last = _parse_day(today, "today") - timedelta(days=1)
    if start is None and end is None:
        return max(first_kept, last - timedelta(days=DEFAULT_REPORT_DAYS - 1)).isoformat(), last.isoformat()
    if start is None or end is None:
        raise InvalidInputError("period", "give both the first and the last day, or neither")
    first = _parse_day(start, "from")
    final = _parse_day(end, "to")
    if first > final:
        raise InvalidInputError("from", "must not be after the last day")
    if final > last:
        raise InvalidInputError("to", "must be a day that has ended")
    if first < first_kept:
        raise InvalidInputError("from", "is earlier than figures are kept")
    if (final - first).days + 1 > REPORT_MAX_DAYS:
        raise InvalidInputError("period", f"must be at most {REPORT_MAX_DAYS} days")
    return first.isoformat(), final.isoformat()
