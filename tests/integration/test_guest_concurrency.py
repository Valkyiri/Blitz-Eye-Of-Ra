"""Concurrency of guest guides (tourism product T6): an administrator's approval racing an editor's edits, a
withdrawal racing guests' counting, and concurrent counting of one figure.

SYNTHETIC organisations and users (``tests/portal_world.py``), real threads, the real SQLite store and the
application services. An approval names the versions the administrator saw and runs in ``BEGIN IMMEDIATE``
with every edit, so whichever order the threads take, guests are shown a guide only in a version an
administrator approved: an edit that commits after an approval takes the guide out of the preview, and an
approval of a version that an edit has replaced is refused. Counting is serialised the same way: no event is
lost or counted twice."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.portal_store import SqlitePortalStore
from eye_of_ra.application.guest import GuestService
from eye_of_ra.application.portal import PortalService
from eye_of_ra.domain.guest_guides import GuideStatus, GuideUnavailableError
from eye_of_ra.domain.tenancy import ConflictError, Principal
from tests.portal_world import Tenant, seed

pytestmark = pytest.mark.integration

SPHINX = "lm_great_sphinx"
QAITBAY = "lm_qaitbay_citadel"
SUPPORTED = frozenset({SPHINX, QAITBAY})
ROUNDS = 12


def _who(user: Any) -> Principal:
    return Principal(user.user_id, user.session_version)


def _run(workers: list[Callable[[], None]]) -> list[BaseException]:
    errors: list[BaseException] = []
    start = threading.Barrier(len(workers))

    def wrap(work: Callable[[], None]) -> None:
        start.wait()
        try:
            work()
        except BaseException as exc:  # reported back to the test
            errors.append(exc)

    threads = [threading.Thread(target=wrap, args=(work,)) for work in workers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return errors


@pytest.fixture
def world(tmp_path: Path) -> tuple[SqlitePortalStore, PortalService, GuestService, Tenant]:
    store = SqlitePortalStore(tmp_path / "portal.sqlite3")
    store.initialise()
    a, _b, _operator, _outsider = seed(store)
    return (
        store,
        PortalService(store, supported_landmarks=lambda: SUPPORTED),
        GuestService(store, supported_landmarks=lambda: SUPPORTED),
        a,
    )


def test_an_approval_racing_an_edit_never_shows_guests_an_unapproved_version(
    world: tuple[SqlitePortalStore, PortalService, GuestService, Tenant],
) -> None:
    _store, portal, guests, a = world
    admin, editor = _who(a.admin), _who(a.editor)
    for round_number in range(ROUNDS):
        route = portal.create_itinerary(editor, a.tenant_id, f"Route {round_number}", "", [SPHINX])
        made = portal.create_link(
            editor, a.tenant_id, f"race-{round_number}", "Synthetic", route.itinerary_id
        )
        outcomes: dict[str, object] = {}

        def approve(
            link_id: str = made.link_id,
            versions: tuple[int, int] = (made.version, route.version),
            outcomes: dict[str, object] = outcomes,
        ) -> None:
            try:
                outcomes["approval"] = portal.set_guide(admin, a.tenant_id, link_id, "preview", *versions)
            except ConflictError as exc:
                outcomes["approval"] = exc

        def edit(
            itinerary_id: str = route.itinerary_id,
            version: int = route.version,
            outcomes: dict[str, object] = outcomes,
        ) -> None:
            outcomes["edit"] = portal.update_itinerary(
                editor, a.tenant_id, itinerary_id, "Edited", "", [QAITBAY], version
            )

        assert _run([approve, edit]) == []
        guide = next(item for item in portal.guides(admin, a.tenant_id) if item.link_id == made.link_id)
        approval = outcomes["approval"]
        if isinstance(approval, ConflictError):
            # the edit committed first: the approval named a replaced version and was refused
            assert approval.kind == "edited_since" and guide.status is GuideStatus.DRAFT
        else:
            # the approval committed first: the edit that followed took the guide out of the preview
            assert guide.status is GuideStatus.CHANGED and guide.code is not None
            with pytest.raises(GuideUnavailableError):
                guests.guide(guide.code)


def test_a_withdrawal_racing_counting_counts_only_while_the_guide_was_shown(
    world: tuple[SqlitePortalStore, PortalService, GuestService, Tenant],
) -> None:
    store, portal, guests, a = world
    admin, editor = _who(a.admin), _who(a.editor)
    route = portal.create_itinerary(editor, a.tenant_id, "Route", "", [SPHINX])
    made = portal.create_link(editor, a.tenant_id, "withdrawn", "Synthetic", route.itinerary_id)
    code = portal.set_guide(admin, a.tenant_id, made.link_id, "preview", made.version, route.version).code
    assert code is not None
    counted: list[bool] = []
    refused: list[BaseException] = []
    lock = threading.Lock()

    def count(index: int) -> Callable[[], None]:
        def work() -> None:
            for step in range(10):
                key = f"{index:02d}{step:02d}".ljust(22, "k")
                try:
                    result = guests.count(code, "opened", None, key, "granted")
                except GuideUnavailableError as exc:
                    with lock:
                        refused.append(exc)
                else:
                    with lock:
                        counted.append(result)

        return work

    def withdraw() -> None:
        portal.set_guide(admin, a.tenant_id, made.link_id, "disabled")

    assert _run([count(i) for i in range(5)] + [withdraw]) == []
    assert len(counted) + len(refused) == 50 and all(counted)
    connection = sqlite3.connect(store.path)
    try:
        stored = connection.execute("SELECT coalesce(sum(count), 0) FROM guest_counts").fetchone()[0]
    finally:
        connection.close()
    assert stored == len(counted)  # every counted event is stored once, and no refused one
    with pytest.raises(GuideUnavailableError):
        guests.guide(code)


def test_the_same_event_sent_at_once_from_many_threads_is_counted_once(
    world: tuple[SqlitePortalStore, PortalService, GuestService, Tenant],
) -> None:
    store, portal, guests, a = world
    admin, editor = _who(a.admin), _who(a.editor)
    route = portal.create_itinerary(editor, a.tenant_id, "Route", "", [SPHINX])
    made = portal.create_link(editor, a.tenant_id, "replayed", "Synthetic", route.itinerary_id)
    code = portal.set_guide(admin, a.tenant_id, made.link_id, "preview", made.version, route.version).code
    assert code is not None
    results: list[bool] = []
    lock = threading.Lock()

    def send() -> None:
        result = guests.count(code, "opened", None, "R" * 22, "granted")
        with lock:
            results.append(result)

    assert _run([send for _ in range(8)]) == []
    assert sorted(results) == [False] * 7 + [True]
    connection = sqlite3.connect(store.path)
    try:
        assert connection.execute("SELECT count FROM guest_counts").fetchall() == [(1,)]
    finally:
        connection.close()
