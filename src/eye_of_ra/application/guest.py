"""What a guest can do with a guide (tourism product T6, D-045 Proposed; D-Q45 OPEN): read it, and, only when
the guest's page has their agreement, have one opening or one opened place counted.

No account, identity, cookie or stored identifier is involved. An event carries a random key the guest's page
makes for that event alone: the same key is counted once (a repeated or replayed request adds nothing), and
keys are kept in this process's memory only, for a day at most, never with the figures. Two openings of the
page are two openings: the figures count openings and opened places, never visitors.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import replace
from typing import Final

from eye_of_ra.application.portal import utc_now
from eye_of_ra.domain.guest_guides import (
    DEFAULT_RETENTION_DAYS,
    EVENT_KEY,
    GuestEvent,
    GuestGuide,
    day_of,
    is_code,
    kept_from,
)
from eye_of_ra.domain.portal_ports import PortalStore
from eye_of_ra.domain.tenancy import LANDMARK_ID, InvalidInputError, NotFoundError, is_id

CONSENT_GIVEN: Final = "granted"
KEY_CAPACITY: Final = 100_000
KEY_SECONDS: Final = 86_400.0


class EventKeys:
    """The keys of the events counted lately, in memory: at most ``capacity``, each for ``seconds``. When
    full, the oldest key is forgotten first, so a replay of an event whose key was forgotten (after a day, or
    sooner when many events arrive) is counted again, as after a restart of the process: documented limits.
    A key stops an exact replay only; a new key costs nothing, so how many events are counted is bounded by
    the per-minute limits, not by the keys (T6 review I4). The keys are one store for every organisation, so
    one organisation's events can push another's keys out, and an organisation can learn, coarsely and a day
    later, whether the events of all organisations since one of its own keys reached the capacity: it sends
    that key again and sees whether its own figure grows (post-fix review C-1, narrow check D-F4; a residual
    for D-Q45, not partitioned here)."""

    def __init__(
        self,
        capacity: int = KEY_CAPACITY,
        seconds: float = KEY_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._capacity = capacity
        self._seconds = seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._keys: OrderedDict[str, float] = OrderedDict()

    def claim(self, key: str) -> bool:
        """True for a key not counted lately, which is then held; False for one already held."""
        now = self._clock()
        with self._lock:
            while self._keys and next(iter(self._keys.values())) <= now:
                self._keys.popitem(last=False)
            if key in self._keys:
                return False
            while len(self._keys) >= self._capacity:
                self._keys.popitem(last=False)
            self._keys[key] = now + self._seconds
            return True

    def release(self, key: str) -> None:
        """A key whose event was not counted (refused or failed) may be sent again."""
        with self._lock:
            self._keys.pop(key, None)


class GuestService:
    """``supported_landmarks`` is the running service's catalogue: a guide shows, and counts, only places
    that the tourist service can show."""

    def __init__(
        self,
        store: PortalStore,
        supported_landmarks: Callable[[], frozenset[str]],
        clock: Callable[[], str] = utc_now,
        kept_days: int = DEFAULT_RETENTION_DAYS,
        keys: EventKeys | None = None,
    ) -> None:
        self._store = store
        self._supported = supported_landmarks
        self._clock = clock
        kept_from(day_of(clock()), kept_days)  # refuses a period out of range when the service is built
        self._kept_days = kept_days
        self._keys = keys if keys is not None else EventKeys()

    def guide(self, code: object) -> GuestGuide:
        """The public view of a guide guests may open now. Unknown or malformed: ``NotFoundError``; known
        but not shown (withdrawn, changed since its approval, organisation suspended):
        ``GuideUnavailableError``."""
        if not isinstance(code, str) or not is_code(code):
            raise NotFoundError("guide")
        with self._store.guest_transaction(write=False) as tx:
            found = tx.guest_guide(code)
        supported = self._supported()
        return replace(found, stops=tuple(stop for stop in found.stops if stop in supported))

    def purge(self) -> int:
        """Deletes the expired figures of every organisation now: the service does it when it starts and
        then every hour while it runs, whatever requests arrive (T6 review F2, final review F3), as it does
        whenever figures are counted or read."""
        with self._store.guest_transaction(write=True) as tx:
            return tx.purge(day_of(self._clock()), self._kept_days)

    def count(
        self,
        code: object,
        event: object,
        landmark_id: object,
        key: object,
        consent: object,
        admit: Callable[[str], bool] | None = None,
    ) -> bool:
        """Adds one to the guide's figure for today (origin ``local_preview``). False when the event is not
        counted: its key was seen, the per-minute limits are reached (``admit`` says no), or the day's figure
        is at its bound. The guide and the place are checked in a read-only transaction first (a refused or
        made-up event takes no write lock and uses up no limit; T6 review F4 and post-fix finding 2), then
        ``admit`` is asked with the opaque key of the guide's organisation (its limit of all guides is its
        own: T6 final review F2), then the count is written in a transaction that checks the guide again.
        The day is read once that transaction holds the write lock, so that no event is written to a day that
        ended before it was counted (a report of that day may already have been read; T6 final review F4)."""
        if not isinstance(code, str) or not is_code(code):
            raise NotFoundError("guide")
        if consent != CONSENT_GIVEN:
            raise InvalidInputError("consent", "an event is sent only with the guest's agreement")
        try:
            kind = GuestEvent(str(event))
        except ValueError as exc:
            raise InvalidInputError("event", "must be opened or landmark_viewed") from exc
        if landmark_id is not None and not is_id(LANDMARK_ID, landmark_id):
            raise InvalidInputError("landmark_id", "must be a landmark identifier")
        place = landmark_id if isinstance(landmark_id, str) else None
        if kind is GuestEvent.LANDMARK_VIEWED and place not in self._supported():
            raise InvalidInputError("landmark_id", "is not a place this service shows")
        if not isinstance(key, str) or EVENT_KEY.fullmatch(key) is None:
            raise InvalidInputError("key", "must be 22 characters of base64url")
        if not self._keys.claim(key):
            return False
        try:
            with self._store.guest_transaction(write=False) as tx:
                found = tx.guest_guide(code)  # the guide exists and guests may open it now
            if kind is GuestEvent.OPENED and place is not None:
                raise InvalidInputError("landmark_id", "an opening names no place")
            if kind is GuestEvent.LANDMARK_VIEWED and place not in found.stops:
                raise InvalidInputError("landmark_id", "is not a place of this guide")
            if admit is not None and not admit(found.limit_key):
                # over the limit: not counted, and answered as any event is, so that the answer tells nobody
                # how many events arrived (post-fix finding 1)
                self._keys.release(key)
                return False
            with self._store.guest_transaction(write=True) as tx:
                # the write lock is held: read the day now, not before the wait for it (final review F4)
                return tx.count(code, kind, place, day_of(self._clock()), self._kept_days)
        except BaseException:
            self._keys.release(key)
            raise
