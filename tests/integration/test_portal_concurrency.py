"""Concurrency of the partner portal (tourism product T5): membership changes racing with writes.

SYNTHETIC organisations and users (``tests/portal_world.py``), real threads, the real SQLite store and the
application service. A write runs in ``BEGIN IMMEDIATE`` and reads the caller's membership inside that same
transaction, so writes are serialised with membership changes. The tests check the consequences: no write by
a member is ordered after that member's removal (the audit log's sequence is the order), a stale edit never
overwrites a newer one, and two administrators demoting each other always leave one."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.portal_store import SqlitePortalStore
from eye_of_ra.application.portal import PortalService
from eye_of_ra.domain.tenancy import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    OrganisationSuspendedError,
    Principal,
    Role,
)
from tests.portal_world import Tenant, seed

pytestmark = pytest.mark.integration

SUPPORTED = frozenset({"lm_great_sphinx", "lm_qaitbay_citadel"})
THREADS = 6
ROUNDS = 15


@pytest.fixture
def setup(tmp_path: Path) -> tuple[PortalService, SqlitePortalStore, Tenant, Tenant, Any]:
    store = SqlitePortalStore(tmp_path / "portal.sqlite3")
    store.initialise()
    a, b, operator, _outsider = seed(store)
    return PortalService(store, supported_landmarks=lambda: SUPPORTED), store, a, b, operator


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


def _audit(store: SqlitePortalStore, tenant: Tenant) -> list[tuple[int, str, str | None]]:
    connection = sqlite3.connect(store.path)
    try:
        rows = connection.execute(
            "SELECT seq, action, actor_user_id FROM audit_log WHERE tenant_id = ? ORDER BY seq",
            (tenant.tenant_id,),
        ).fetchall()
        return [(int(seq), str(action), actor) for seq, action, actor in rows]
    finally:
        connection.close()


def test_no_write_by_a_removed_member_is_ordered_after_the_removal(setup: Any) -> None:
    service, store, a, _b, _operator = setup
    outcomes: list[str] = []
    lock = threading.Lock()

    def editor() -> None:
        for index in range(ROUNDS):
            try:
                service.create_itinerary(
                    _who(a.editor), a.tenant_id, f"Round {index}", "", ["lm_great_sphinx"]
                )
                result = "created"
            except NotFoundError:
                result = "refused"
            with lock:
                outcomes.append(result)

    def admin() -> None:
        service.remove_member(_who(a.admin), a.tenant_id, a.editor.user_id)

    errors = _run([editor, editor, editor, admin])
    assert errors == []
    records = _audit(store, a)
    removal = next(seq for seq, action, _actor in records if action == "member.removed")
    created = [
        seq for seq, action, actor in records if action == "itinerary.created" and actor == a.editor.user_id
    ]
    assert all(seq < removal for seq in created)  # serialised: nothing after the removal
    assert len(created) == outcomes.count("created")  # every accepted write was audited, once
    assert set(outcomes) <= {"created", "refused"}
    with pytest.raises(NotFoundError):
        service.itineraries(_who(a.editor), a.tenant_id)


def test_a_stale_edit_never_overwrites_a_newer_one(setup: Any) -> None:
    service, store, a, _b, _operator = setup
    itinerary = service.create_itinerary(_who(a.editor), a.tenant_id, "Original", "", ["lm_great_sphinx"])
    wins: list[str] = []
    conflicts: list[int] = []
    lock = threading.Lock()

    def edit(user: Any, title: str) -> Callable[[], None]:
        def work() -> None:
            try:
                service.update_itinerary(
                    _who(user), a.tenant_id, itinerary.itinerary_id, title, "", ["lm_qaitbay_citadel"], 1
                )
                with lock:
                    wins.append(title)
            except ConflictError:
                with lock:
                    conflicts.append(1)

        return work

    errors = _run([edit(a.editor if i % 2 else a.admin, f"Edit {i}") for i in range(THREADS)])
    assert errors == [] and len(wins) == 1 and len(conflicts) == THREADS - 1
    final = service.itinerary(_who(a.viewer), a.tenant_id, itinerary.itinerary_id)
    assert (final.title, final.version) == (wins[0], 2)
    assert [action for _seq, action, _actor in _audit(store, a)].count("itinerary.updated") == 1


def test_two_administrators_demoting_each_other_leave_one(setup: Any) -> None:
    service, store, _a, _b, operator = setup
    for round_number in range(5):
        with store.admin_transaction() as tx:
            first = tx.add_user(f"Synthetic admin X{round_number}")
            second = tx.add_user(f"Synthetic admin Y{round_number}")
        tenant_id = service.operator_create_organisation(
            _who(operator), f"Synthetic race {round_number}", first.user_id
        ).tenant_id
        service.operator_enrol(_who(operator), tenant_id, second.user_id, "admin")
        outcomes: list[str] = []

        def demote(actor: Any, target: str, tenant: str = tenant_id, sink: list[str] = outcomes) -> None:
            try:
                service.set_role(_who(actor), tenant, target, "editor")
                sink.append("done")
            except (ForbiddenError, ConflictError):
                sink.append("refused")

        errors = _run([partial(demote, first, second.user_id), partial(demote, second, first.user_id)])
        assert errors == [] and sorted(outcomes) == ["done", "refused"]
        winner = first if service.organisation(_who(first), tenant_id).role is Role.ADMIN else second
        roles = [member.role for member in service.members(_who(winner), tenant_id)]
        assert roles.count(Role.ADMIN) == 1


def test_one_slug_one_link_under_concurrent_creation(setup: Any) -> None:
    service, _store, a, _b, _operator = setup
    created: list[str] = []
    refused: list[str] = []

    def make() -> None:
        try:
            created.append(
                service.create_link(_who(a.editor), a.tenant_id, "same-slug", "Same", None).link_id
            )
        except ConflictError as exc:
            refused.append(exc.kind)

    errors = _run([make for _ in range(THREADS)])
    assert errors == [] and len(created) == 1 and refused == ["slug_taken"] * (THREADS - 1)
    assert [link.slug for link in service.links(_who(a.viewer), a.tenant_id)] == ["same-slug"]


def test_no_write_lands_after_an_organisation_is_suspended(setup: Any) -> None:
    service, store, a, _b, operator = setup
    accepted: list[int] = []

    def editor() -> None:
        for index in range(ROUNDS):
            try:
                service.create_link(
                    _who(a.editor), a.tenant_id, f"l-{threading.get_ident() % 9973}-{index}", "L", None
                )
                accepted.append(1)
            except OrganisationSuspendedError:
                pass

    def suspend() -> None:
        service.operator_set_status(_who(operator), a.tenant_id, "suspended")

    assert _run([editor, editor, suspend]) == []
    records = _audit(store, a)
    suspended_at = next(seq for seq, action, _actor in records if action == "organisation.status_changed")
    links = [seq for seq, action, _actor in records if action == "link.created"]
    assert all(seq < suspended_at for seq in links) and len(links) == len(accepted)


def test_one_enrolment_under_concurrent_requests(setup: Any) -> None:
    """The platform enrols a user once, however many requests race (review finding M3's new path)."""
    service, store, a, _b, operator = setup
    with store.admin_transaction() as tx:
        newcomer = tx.add_user("Synthetic racer")
    outcomes: list[str] = []
    lock = threading.Lock()

    def enrol() -> None:
        try:
            service.operator_enrol(_who(operator), a.tenant_id, newcomer.user_id, "viewer")
            result = "added"
        except ConflictError as exc:
            result = exc.kind
        with lock:
            outcomes.append(result)

    assert _run([enrol for _ in range(THREADS)]) == []
    assert sorted(outcomes) == ["added"] + ["already_member"] * (THREADS - 1)
    added = [record for record in _audit(store, a) if record[1] == "member.added"]
    assert len(added) == 4  # three seeded members and this one, once
