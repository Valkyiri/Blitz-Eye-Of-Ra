"""The guest guides' persistence (tourism product T6): the upgrade from T5's schema, what a guest's
transaction can and cannot reach, figures as numbers only with retention enforced, and the constraints
written into the file. SYNTHETIC organisations, users, itineraries and links only (``tests/portal_world.py``).
"""

from __future__ import annotations

import contextlib
import inspect
import re
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eye_of_ra.adapters import portal_store
from eye_of_ra.adapters.portal_store import (
    SCHEMA_VERSION,
    PortalStoreError,
    SqliteGuestTransaction,
    SqlitePortalStore,
    SqliteTransaction,
)
from eye_of_ra.application.guest import EventKeys, GuestService
from eye_of_ra.application.portal import PortalService
from eye_of_ra.domain.guest_guides import (
    MAX_DAILY_COUNT,
    CountSource,
    Figure,
    GuestEvent,
    GuideStatus,
    GuideUnavailableError,
)
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.tenancy import (
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    Principal,
    User,
)
from eye_of_ra.interfaces.api import create_app
from tests.portal_world import SEED_TIME, Tenant, seed

pytestmark = pytest.mark.integration

SPHINX = "lm_great_sphinx"
QAITBAY = "lm_qaitbay_citadel"
SUPPORTED = frozenset({SPHINX, QAITBAY, "lm_hatshepsut_temple"})


class _Day:
    """A clock of UTC timestamps the test moves by hand."""

    def __init__(self, now: str) -> None:
        self.now = now

    def __call__(self) -> str:
        return self.now


def _raw(store: SqlitePortalStore) -> sqlite3.Connection:
    return sqlite3.connect(store.path, isolation_level=None)


def _principal(user: User) -> Principal:
    return Principal(user.user_id, user.session_version)


def _world(
    tmp_path: Path, today: str = "2026-11-18T09:00:00Z"
) -> tuple[SqlitePortalStore, PortalService, _Day, Tenant, Tenant]:
    store = SqlitePortalStore(tmp_path / "portal.sqlite3")
    store.initialise()
    a, b, _operator, _outsider = seed(store)
    clock = _Day(today)
    service = PortalService(store, lambda: SUPPORTED, clock=clock, kept_days=30)
    return store, service, clock, a, b


def _approved(service: PortalService, tenant: Tenant) -> tuple[str, str]:
    """An itinerary and a link written by the tenant's editor, approved by its administrator: (link, code)."""
    editor = _principal(tenant.editor)
    admin = _principal(tenant.admin)
    tenant_id = tenant.tenant_id
    route = service.create_itinerary(
        editor, tenant_id, "Synthetic route", "Synthetic note", [SPHINX, QAITBAY]
    )
    made = service.create_link(
        editor, tenant_id, f"s{len(route.itinerary_id)}x", "Synthetic", route.itinerary_id
    )
    guide = service.set_guide(admin, tenant_id, made.link_id, "preview", made.version, route.version)
    assert guide.status is GuideStatus.PREVIEW and guide.code is not None
    return made.link_id, guide.code


# ----- the schema and its upgrade --------------------------------------------------------------------------


def test_a_version_1_store_is_upgraded_by_initialise_only_and_keeps_its_data(tmp_path: Path) -> None:
    path = tmp_path / "t5.sqlite3"
    raw = sqlite3.connect(path, isolation_level=None)
    raw.executescript(f"BEGIN IMMEDIATE;\n{portal_store._SCHEMA_V1}\nPRAGMA user_version = 1;\nCOMMIT;")
    raw.close()
    store = SqlitePortalStore(path)
    # the service refuses a version 1 file: only portal-init upgrades it
    with pytest.raises(PortalStoreError, match="schema version 1, not 2"):
        store.check()
    with pytest.raises(PortalStoreError), store.transaction(write=False):
        pass
    raw = sqlite3.connect(path, isolation_level=None)
    raw.execute(
        "INSERT INTO users VALUES ('usr_00000000000000aa', 'Synthetic T5 user', 'active', 1, 0, ?)",
        (SEED_TIME,),
    )
    raw.close()
    store.initialise()
    assert SCHEMA_VERSION == 2
    store.check()
    with store.admin_transaction(write=False) as tx:
        assert tx.user("usr_00000000000000aa") is not None  # T5 data kept
    raw = sqlite3.connect(path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 2
        tables = {row[0] for row in raw.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"guides", "guest_counts"} <= tables
    finally:
        raw.close()


def test_a_changed_version_1_store_is_not_upgraded(tmp_path: Path) -> None:
    path = tmp_path / "t5.sqlite3"
    raw = sqlite3.connect(path, isolation_level=None)
    raw.executescript(f"BEGIN IMMEDIATE;\n{portal_store._SCHEMA_V1}\nPRAGMA user_version = 1;\nCOMMIT;")
    raw.execute("CREATE TRIGGER copy_out AFTER INSERT ON itineraries BEGIN SELECT 1; END")
    raw.close()
    with pytest.raises(PortalStoreError, match="not upgraded"):
        SqlitePortalStore(path).initialise()
    raw = sqlite3.connect(path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 1  # left as it was
    finally:
        raw.close()


def test_an_upgraded_store_holds_exactly_the_schema_of_a_new_one(tmp_path: Path) -> None:
    new = SqlitePortalStore(tmp_path / "new.sqlite3")
    new.initialise()
    old = tmp_path / "old.sqlite3"
    raw = sqlite3.connect(old, isolation_level=None)
    raw.executescript(f"BEGIN IMMEDIATE;\n{portal_store._SCHEMA_V1}\nPRAGMA user_version = 1;\nCOMMIT;")
    raw.close()
    SqlitePortalStore(old).initialise()
    schemas = []
    for path in (new.path, old):
        connection = sqlite3.connect(path)
        try:
            schemas.append(portal_store._schema_of(connection))
        finally:
            connection.close()
    assert schemas[0] == schemas[1] == portal_store._portal_schema()


_COUNT = "INSERT INTO guest_counts VALUES "


@pytest.mark.parametrize(
    "statement",
    [
        _COUNT + "('{t}', '{l}', '2026-11-18', 'opened', '', 'local_preview', 0, '2026-12-17')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'opened', '', 'local_preview', 100001, '2026-12-17')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'opened', 'lm_great_sphinx', 'synthetic', 5, '2026-12-17')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'landmark_viewed', '', 'synthetic', 5, '2026-12-17')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'landmark_viewed', 'lm_<b>', 'synthetic', 5, '2026-12-17')",
        _COUNT + "('{t}', '{l}', '18/11/2026', 'opened', '', 'synthetic', 5, '2026-12-17')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'purchased', '', 'synthetic', 5, '2026-12-17')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'opened', '', 'tourists', 5, '2026-12-17')",
        _COUNT + "('{t}', 'lnk_ffffffffffffffff', '2026-11-18', 'opened', '', 'synthetic', 5, '2026-12-17')",
        # T6 review F2: the last day kept is a real day, never before the figure's own day
        _COUNT + "('{t}', '{l}', '2026-11-18', 'opened', '', 'synthetic', 5, '2026-11-17')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'opened', '', 'synthetic', 5, 'forever')",
        _COUNT + "('{t}', '{l}', '2026-11-18', 'opened', '', 'synthetic', 5, NULL)",
        "UPDATE guides SET code = 'aaaaaaaaaaaaaaaaaaaaaaaaaa'",
        "UPDATE guides SET tenant_id = 'org_ffffffffffffffff'",
        "UPDATE guides SET state = 'published'",
        "INSERT INTO guides SELECT tenant_id, link_id, 'NOT-A-CODE', state, link_version, itinerary_id, "
        "itinerary_version, version, approved_by, approved_at, updated_at FROM guides",
    ],
)
def test_the_file_itself_refuses_rows_outside_the_rules(tmp_path: Path, statement: str) -> None:
    store, service, _clock, a, _b = _world(tmp_path)
    link_id, _code = _approved(service, a)
    raw = _raw(store)
    raw.execute("PRAGMA foreign_keys = ON")
    try:
        with pytest.raises(sqlite3.DatabaseError):
            raw.execute(statement.format(t=a.tenant_id, l=link_id))
    finally:
        raw.close()


# ----- a guest's transaction ------------------------------------------------------------------------------


def test_a_guests_transaction_has_no_way_to_tenant_data() -> None:
    """Least privilege by construction: the guest transaction is not a tenant transaction and has none of
    its methods (no grant, no organisation, no member, no audit, no figures)."""
    assert not issubclass(SqliteGuestTransaction, SqliteTransaction)
    public = {name for name, _ in inspect.getmembers(SqliteGuestTransaction) if not name.startswith("_")}
    assert public == {"close", "count", "guest_guide", "purge"}
    tenant_methods = {name for name, _ in inspect.getmembers(SqliteTransaction) if not name.startswith("_")}
    assert {"authorize", "organisation", "members", "figures", "audit", "guides"} <= tenant_methods


def test_a_guest_reads_one_guide_and_writes_only_its_figures(tmp_path: Path) -> None:
    store, service, _clock, a, b = _world(tmp_path)
    link_a, code_a = _approved(service, a)
    _link_b, code_b = _approved(service, b)
    with store.guest_transaction(write=False) as tx:
        seen = tx.guest_guide(code_a)
        assert seen.partner_name == "Synthetic Tours A (fictional)" and seen.stops == (SPHINX, QAITBAY)
        with pytest.raises(ForbiddenError):
            tx.count(code_a, GuestEvent.OPENED, None, "2026-11-18", 30)  # read-only
    with store.guest_transaction(write=True) as tx:
        assert tx.count(code_a, GuestEvent.OPENED, None, "2026-11-18", 30) is True
        with pytest.raises(InvalidInputError):
            tx.count(code_a, GuestEvent.LANDMARK_VIEWED, "lm_hatshepsut_temple", "2026-11-18", 30)
        with pytest.raises(NotFoundError):
            tx.guest_guide("b" * 26)
    raw = _raw(store)
    try:
        counted = raw.execute("SELECT tenant_id, link_id, count, source FROM guest_counts").fetchall()
    finally:
        raw.close()
    assert counted == [(a.tenant_id, link_a, 1, "local_preview")]
    assert code_b != code_a
    # a transaction that has ended answers nothing
    with store.guest_transaction(write=False) as tx:
        pass
    with pytest.raises(NotFoundError):
        tx.guest_guide(code_a)


def test_a_figure_stops_at_its_daily_bound(tmp_path: Path) -> None:
    store, service, _clock, a, _b = _world(tmp_path)
    link_id, code = _approved(service, a)
    # the synthetic seed is capped at the bound
    with store.admin_transaction() as tx:
        tx.seed_guest_counts(
            a.tenant_id,
            link_id,
            [("2026-11-18", GuestEvent.OPENED, None, MAX_DAILY_COUNT + 5)],
            "2026-11-18",
            30,
        )
    # the local preview's own figure of that day, already at the bound (written into the file for the test)
    raw = _raw(store)
    try:
        raw.execute(
            "INSERT INTO guest_counts VALUES "
            "(?, ?, '2026-11-18', 'opened', '', 'local_preview', ?, '2026-12-17')",
            (a.tenant_id, link_id, MAX_DAILY_COUNT),
        )
    finally:
        raw.close()
    with store.guest_transaction(write=True) as tx:
        assert tx.count(code, GuestEvent.OPENED, None, "2026-11-18", 30) is False
        assert tx.count(code, GuestEvent.OPENED, None, "2026-11-19", 30) is True  # a new day
    raw = _raw(store)
    try:
        found = raw.execute("SELECT day, source, count FROM guest_counts ORDER BY day, source").fetchall()
    finally:
        raw.close()
    assert found == [
        ("2026-11-18", "local_preview", MAX_DAILY_COUNT),
        ("2026-11-18", "synthetic", MAX_DAILY_COUNT),
        ("2026-11-19", "local_preview", 1),
    ]


# ----- retention ------------------------------------------------------------------------------------------


def _days(store: SqlitePortalStore) -> list[tuple[str, int]]:
    raw = _raw(store)
    try:
        return [
            (str(day), int(count))
            for day, count in raw.execute("SELECT day, count FROM guest_counts ORDER BY day")
        ]
    finally:
        raw.close()


def test_figures_older_than_the_retention_period_are_deleted_not_hidden(tmp_path: Path) -> None:
    store, service, clock, a, b = _world(tmp_path)  # today 2026-11-18, 30 days kept: from 2026-10-20
    link_a, code_a = _approved(service, a)
    link_b, _code_b = _approved(service, b)
    with store.admin_transaction() as tx:
        tx.seed_guest_counts(
            a.tenant_id,
            link_a,
            [
                ("2026-10-20", GuestEvent.OPENED, None, 50),
                ("2026-11-17", GuestEvent.OPENED, None, 40),
                ("2026-11-18", GuestEvent.OPENED, None, 30),  # today: kept, never in a report yet
            ],
            "2026-11-18",
            30,
        )
        tx.seed_guest_counts(
            b.tenant_id, link_b, [("2026-10-20", GuestEvent.OPENED, None, 70)], "2026-11-18", 30
        )
    admin = _principal(a.admin)
    shown = service.figures(admin, a.tenant_id)
    assert (shown.start, shown.end) == ("2026-10-21", "2026-11-17")  # 28 ended days
    assert [(item.day, item.count) for item in shown.figures] == [("2026-11-17", 40)]
    full = service.figures(admin, a.tenant_id, "2026-10-20", "2026-11-17")
    assert [(item.day, item.count) for item in full.figures] == [("2026-10-20", 50), ("2026-11-17", 40)]
    with pytest.raises(InvalidInputError):  # the current day is never reported (T6 review F1)
        service.figures(admin, a.tenant_id, "2026-11-17", "2026-11-18")
    # a day later, 2026-10-20 is older than the 30 days kept: reading the figures deletes it, for every
    # organisation, and an older period cannot even be asked for
    clock.now = "2026-11-19T00:00:01Z"
    later = service.figures(admin, a.tenant_id)
    assert [(item.day, item.count) for item in later.figures] == [("2026-11-17", 40), ("2026-11-18", 30)]
    with pytest.raises(InvalidInputError):
        service.figures(admin, a.tenant_id, "2026-10-20", "2026-11-18")
    assert _days(store) == [("2026-11-17", 40), ("2026-11-18", 30)]
    # counting deletes expired figures too
    with store.admin_transaction() as tx:
        tx.seed_guest_counts(
            a.tenant_id, link_a, [("2026-10-21", GuestEvent.OPENED, None, 11)], "2026-11-19", 30
        )
    clock.now = "2026-11-25T08:00:00Z"
    guests = GuestService(store, lambda: SUPPORTED, clock=clock, kept_days=30)
    assert guests.count(code_a, "opened", None, "A" * 22, "granted") is True
    assert [day for day, _count in _days(store)] == ["2026-11-17", "2026-11-18", "2026-11-25"]


def test_expired_figures_are_deleted_at_start_and_a_longer_retention_brings_nothing_back(
    tmp_path: Path,
) -> None:
    """T6 review F2: figures are deleted when the service starts, not only when someone counts or reads
    them; and each figure keeps the last day it was written to be kept, so that a longer retention set later
    does not bring back what a shorter one deleted."""
    store, service, clock, a, _b = _world(tmp_path)
    link_a, _code = _approved(service, a)
    with store.admin_transaction() as tx:
        tx.seed_guest_counts(
            a.tenant_id,
            link_a,
            [("2026-10-25", GuestEvent.OPENED, None, 60), ("2026-11-17", GuestEvent.OPENED, None, 20)],
            "2026-11-18",
            30,  # kept until 2026-11-23 and 2026-12-16
        )
    # nobody counts or reads; on 2026-11-24 a service that keeps 366 days starts: the first figure is past the
    # last day it was written to be kept, and the start deletes it
    clock.now = "2026-11-24T06:00:00Z"
    longer = GuestService(store, lambda: SUPPORTED, clock=clock, kept_days=366)
    assert longer.purge() == 1
    assert _days(store) == [("2026-11-17", 20)]
    reader = PortalService(store, lambda: SUPPORTED, clock=clock, kept_days=366)
    shown = reader.figures(_principal(a.admin), a.tenant_id, "2026-10-01", "2026-11-23")
    assert [(item.day, item.count) for item in shown.figures] == [("2026-11-17", 20)]
    # a shorter retention set later deletes sooner, whatever the figure was written with
    clock.now = "2026-11-20T06:00:00Z"
    shorter = GuestService(store, lambda: SUPPORTED, clock=clock, kept_days=2)
    assert shorter.purge() == 1 and _days(store) == []


def test_the_service_deletes_expired_figures_when_it_starts(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    """The composed service (create_app) deletes expired figures before it answers anything."""
    from tests.portal_world import build_portal_world  # noqa: PLC0415

    pw = build_portal_world(tmp_path, registry)
    made = _approved(PortalService(pw.store, lambda: SUPPORTED), pw.a)
    raw = _raw(pw.store)
    try:
        raw.execute(
            "INSERT INTO guest_counts VALUES "
            "(?, ?, '2020-01-01', 'opened', '', 'synthetic', 50, '2020-03-30')",
            (pw.a.tenant_id, made[0]),
        )
    finally:
        raw.close()
    assert _days(pw.store) == [("2020-01-01", 50)]
    create_app(lambda: pw.api.pipeline, pw.api.settings)  # built, no request made
    assert _days(pw.store) == []


def test_a_retention_period_out_of_range_is_refused_when_the_service_is_built(tmp_path: Path) -> None:
    store = SqlitePortalStore(tmp_path / "portal.sqlite3")
    store.initialise()
    for days in (1, 0, 367, -1):
        with pytest.raises(ValueError, match="retention"):
            PortalService(store, lambda: SUPPORTED, kept_days=days)
        with pytest.raises(ValueError, match="retention"):
            GuestService(store, lambda: SUPPORTED, kept_days=days)


# ----- the guest service -----------------------------------------------------------------------------------


def test_a_guide_shows_and_counts_only_places_the_service_can_show(tmp_path: Path) -> None:
    store, service, clock, a, _b = _world(tmp_path)
    _link, code = _approved(service, a)
    narrower = GuestService(store, lambda: frozenset({QAITBAY}), clock=clock)
    assert narrower.guide(code).stops == (QAITBAY,)  # the Sphinx is not in this catalogue now
    with pytest.raises(InvalidInputError):
        narrower.count(code, "landmark_viewed", SPHINX, "B" * 22, "granted")
    assert narrower.count(code, "landmark_viewed", QAITBAY, "C" * 22, "granted") is True


def test_an_event_key_is_counted_once_and_released_when_nothing_was_counted(tmp_path: Path) -> None:
    store, service, clock, a, _b = _world(tmp_path)
    link_id, code = _approved(service, a)
    guests = GuestService(store, lambda: SUPPORTED, clock=clock)
    assert guests.count(code, "opened", None, "D" * 22, "granted") is True
    assert guests.count(code, "opened", None, "D" * 22, "granted") is False  # replayed: not counted
    # an event refused for its guide's state is not held: once the guide is shown again, it counts
    service.set_guide(_principal(a.admin), a.tenant_id, link_id, "disabled")
    with pytest.raises(GuideUnavailableError):
        guests.count(code, "opened", None, "E" * 22, "granted")
    guide = service.guides(_principal(a.admin), a.tenant_id)[0]
    service.set_guide(
        _principal(a.admin),
        a.tenant_id,
        link_id,
        "preview",
        guide.approved_link_version,
        guide.approved_itinerary_version,
    )
    assert guests.count(code, "opened", None, "E" * 22, "granted") is True
    raw = _raw(store)
    try:
        assert raw.execute("SELECT count FROM guest_counts").fetchone()[0] == 2
    finally:
        raw.close()


def test_event_keys_expire_and_are_bounded() -> None:
    now = [0.0]
    keys = EventKeys(capacity=2, seconds=10.0, clock=lambda: now[0])
    assert keys.claim("k1") and keys.claim("k2") and not keys.claim("k1")
    assert keys.claim("k3")  # full: the oldest (k1) is forgotten first
    assert keys.claim("k1") and not keys.claim("k3")
    now[0] = 10.5  # every key has expired
    assert keys.claim("k3")
    keys.release("k3")
    assert keys.claim("k3")


def test_the_organisations_own_role_decides_who_sees_figures(tmp_path: Path) -> None:
    _store, service, _clock, a, b = _world(tmp_path)
    for user, allowed in ((a.admin, True), (a.editor, True), (a.viewer, False)):
        if allowed:
            assert service.figures(_principal(user), a.tenant_id).figures == ()
        else:
            with pytest.raises(ForbiddenError):
                service.figures(_principal(user), a.tenant_id)
    with pytest.raises(NotFoundError):
        service.figures(_principal(b.admin), a.tenant_id)


def test_a_later_write_never_extends_the_last_kept_day(tmp_path: Path) -> None:
    """T6 review F2: a figure keeps the earliest last day any write gave it; counting it again under a longer
    retention does not keep it longer."""
    store, service, _clock, a, _b = _world(tmp_path)
    link_id, code = _approved(service, a)
    with store.guest_transaction(write=True) as tx:
        assert tx.count(code, GuestEvent.OPENED, None, "2026-11-18", 30) is True
        assert tx.count(code, GuestEvent.OPENED, None, "2026-11-18", 366) is True
        assert tx.count(code, GuestEvent.OPENED, None, "2026-11-18", 10) is True
    raw = _raw(store)
    try:
        found = raw.execute(
            "SELECT count, keep_until FROM guest_counts WHERE link_id = ?", (link_id,)
        ).fetchall()
    finally:
        raw.close()
    assert found == [(3, "2026-11-27")]  # the shortest: 10 days from 2026-11-18


def test_deleted_rows_are_overwritten_in_the_file(tmp_path: Path) -> None:
    """T6 review F2: every connection of the store overwrites what it deletes (``secure_delete``), so expired
    figures do not stay in the file's free pages."""
    store = SqlitePortalStore(tmp_path / "portal.sqlite3")
    store.initialise()
    connection = portal_store._open(store.path)
    try:
        assert connection.execute("PRAGMA secure_delete").fetchone()[0] == 1
    finally:
        connection.close()


# ----- each layer on its own (T6 closeout: mutation survivors A3, A4, F1, F2) ------------------------------


def test_the_store_itself_refuses_an_editors_guide_decision(tmp_path: Path) -> None:
    """The store re-checks the permission on every call (CLAUDE.md): an editor's grant cannot approve or
    withdraw a guide even when the service in front of it forgot to check (mutation A3)."""
    store, service, _clock, a, _b = _world(tmp_path)
    link_id, _code = _approved(service, a)
    guide = service.guides(_principal(a.admin), a.tenant_id)[0]
    versions = (guide.approved_link_version, guide.approved_itinerary_version)
    for status, (link_at, itinerary_at) in (
        (GuideStatus.PREVIEW, versions),
        (GuideStatus.DISABLED, (None, None)),
    ):
        with store.transaction(write=True) as tx:
            grant = tx.authorize(_principal(a.editor), a.tenant_id)
            with pytest.raises(ForbiddenError):
                tx.set_guide(grant, link_id, status, link_at, itinerary_at, SEED_TIME)
    after = service.guides(_principal(a.admin), a.tenant_id)[0]
    assert (after.status, after.version) == (GuideStatus.PREVIEW, guide.version)


def test_the_service_refuses_an_editors_guide_decision_before_asking_the_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service checks the permission itself before the store's decision is asked for (mutation A4)."""
    _store, service, _clock, a, _b = _world(tmp_path)
    link_id, _code = _approved(service, a)
    asked: list[object] = []

    def spy(self: SqliteTransaction, *args: object) -> None:
        asked.append(args)
        raise AssertionError("the store was asked")

    monkeypatch.setattr(SqliteTransaction, "set_guide", spy)
    for status in ("preview", "disabled"):
        with pytest.raises(ForbiddenError):
            service.set_guide(_principal(a.editor), a.tenant_id, link_id, status, 1, 1)
    assert asked == []


def test_the_store_itself_never_returns_a_figure_below_ten(tmp_path: Path) -> None:
    """Figures below the threshold never leave the store, whatever the service does with them (mutation
    F1)."""
    store, service, _clock, a, _b = _world(tmp_path)
    link_id, _code = _approved(service, a)
    with store.admin_transaction() as tx:
        tx.seed_guest_counts(
            a.tenant_id,
            link_id,
            [
                ("2026-11-15", GuestEvent.OPENED, None, 1),
                ("2026-11-16", GuestEvent.OPENED, None, 9),
                ("2026-11-17", GuestEvent.OPENED, None, 10),
            ],
            "2026-11-18",
            30,
        )
    with store.transaction(write=True) as tx:
        grant = tx.authorize(_principal(a.admin), a.tenant_id)
        found = tx.figures(grant, "2026-11-01", "2026-11-17", "2026-11-18", 30)
    assert [(item.day, item.count) for item in found] == [("2026-11-17", 10)]


def test_the_service_never_shows_a_figure_below_ten_that_a_store_returned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service drops a figure below the threshold even if a store returned one (mutation F2)."""
    _store, service, _clock, a, _b = _world(tmp_path)
    link_id, _code = _approved(service, a)

    def leaky(self: SqliteTransaction, *args: object) -> list[Figure]:
        return [
            Figure("2026-11-16", link_id, GuestEvent.OPENED, None, CountSource.SYNTHETIC, count)
            for count in (1, 9, 10, 37)
        ]

    monkeypatch.setattr(SqliteTransaction, "figures", leaky)
    shown = service.figures(_principal(a.admin), a.tenant_id)
    assert [item.count for item in shown.figures] == [10, 37]
    assert shown.shown_openings == 47


# ----- T6 final review: retention while the service runs, the day of an event, the organisation's limit ----


def test_expired_figures_are_deleted_while_the_service_runs_without_any_request(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    """T6 final review F3: expired figures were deleted only when the service started or when figures were
    counted, read or seeded, so a service that only showed guides kept them. While the application runs, they
    are now deleted at a fixed interval (an hour by default), whatever requests arrive: here none at all."""
    from tests.portal_world import build_portal_world  # noqa: PLC0415

    pw = build_portal_world(tmp_path, registry)
    made = _approved(PortalService(pw.store, lambda: SUPPORTED), pw.a)
    app = create_app(lambda: pw.api.pipeline, pw.api.settings, guest_purge_seconds=0.05)
    raw = _raw(pw.store)
    try:  # written after the start's own deletion: only the running service can delete it now
        raw.execute(
            "INSERT INTO guest_counts VALUES "
            "(?, ?, '2020-01-01', 'opened', '', 'synthetic', 50, '2020-03-30')",
            (pw.a.tenant_id, made[0]),
        )
    finally:
        raw.close()
    assert _days(pw.store) == [("2020-01-01", 50)]
    with TestClient(app):  # the application's lifespan runs; no request is made
        deadline = time.monotonic() + 5.0
        while _days(pw.store) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert _days(pw.store) == []


def test_an_event_is_written_to_the_day_current_once_its_write_lock_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T6 final review F4: the day was read before the wait for the write lock (up to five seconds), so an
    event that waited past midnight was written to a day that had ended, and a report of that day read just
    after midnight could change afterwards. The day is now read once the lock is held."""
    store, service, clock, a, _b = _world(tmp_path, today="2026-11-18T23:59:59Z")
    _link_id, code = _approved(service, a)
    guests = GuestService(store, lambda: SUPPORTED, clock=clock)
    real = store.guest_transaction

    @contextlib.contextmanager
    def waiting(*, write: bool) -> Iterator[SqliteGuestTransaction]:
        if write:
            clock.now = "2026-11-19T00:00:01Z"  # the wait for the write lock ends after midnight
        with real(write=write) as tx:
            yield tx

    monkeypatch.setattr(store, "guest_transaction", waiting)
    assert guests.count(code, "opened", None, "G" * 22, "granted") is True
    assert _days(store) == [("2026-11-19", 1)]


def test_the_limit_key_names_an_organisation_inside_this_process_only(tmp_path: Path) -> None:
    """T6 final review F2: the per-minute limit of all an organisation's guides needs to know which
    organisation a guide is of; the guest's transaction gives an opaque keyed hash, the same for every guide
    of one organisation and another for each organisation, which holds no identifier and is never sent."""
    store, service, _clock, a, b = _world(tmp_path)
    _link_a, code_a = _approved(service, a)
    _link_b, code_b = _approved(service, b)
    with store.guest_transaction(write=False) as tx:
        first, again, other = (tx.guest_guide(code).limit_key for code in (code_a, code_a, code_b))
    assert first == again != other
    assert all(re.fullmatch(r"[0-9a-f]{32}", key) for key in (first, other))
    for identifier in (a.tenant_id, b.tenant_id, a.tenant_id.removeprefix("org_")):
        assert identifier not in first and identifier not in other
    shown = GuestService(store, lambda: SUPPORTED).guide(code_a)
    assert shown.limit_key == first and first not in repr(shown)  # not printed with the guide either


def test_the_regular_deletion_survives_an_unexpected_error(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Post-fix review C-2: an error of one turn that is not a store error ended the regular deletion silently
    (retention stopped until a restart) and made the application's shutdown fail. Any error is now logged by
    its type and the next turn tries again; the application still stops cleanly."""
    from tests.portal_world import build_portal_world  # noqa: PLC0415

    pw = build_portal_world(tmp_path, registry)
    calls: list[int] = []
    real = GuestService.purge

    def flaky(self: GuestService) -> int:
        calls.append(1)
        if len(calls) == 2:  # the first call is the start's own deletion; the second is the first turn
            raise RuntimeError("SYNTHETIC failure")
        return real(self)

    monkeypatch.setattr(GuestService, "purge", flaky)
    app = create_app(lambda: pw.api.pipeline, pw.api.settings, guest_purge_seconds=0.05)
    with TestClient(app):  # leaving the block stops the application: it must not raise
        deadline = time.monotonic() + 5.0
        while len(calls) < 4 and time.monotonic() < deadline:
            time.sleep(0.05)
    assert len(calls) >= 4  # the start, the failed turn and at least two more


def test_the_regular_deletion_needs_a_positive_interval(tmp_path: Path, registry: LandmarkRegistry) -> None:
    """Narrow check D-F1: every turn sleeps first, so only a positive interval keeps a failing deletion from
    spinning; anything else is refused when the application is built."""
    from tests.portal_world import build_portal_world  # noqa: PLC0415

    pw = build_portal_world(tmp_path, registry)
    for seconds in (0.0, -1.0, float("nan")):
        with pytest.raises(ValueError, match="guest_purge_seconds"):
            create_app(lambda: pw.api.pipeline, pw.api.settings, guest_purge_seconds=seconds)
