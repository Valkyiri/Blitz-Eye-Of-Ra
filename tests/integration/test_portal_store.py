"""The partner portal's store enforces tenancy itself (tourism product T5, ``adapters/portal_store.py``).

SYNTHETIC organisations and users (``tests/portal_world.py``). These tests go around the application layer:
they use the store directly, hand-build grants, reuse grants across transactions and write raw SQL, to show
that the persistence layer refuses what a defect above it could ask for."""

from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from eye_of_ra.adapters.portal_store import (
    SCHEMA_VERSION,
    PortalStoreError,
    SqliteAdminTransaction,
    SqlitePortalStore,
)
from eye_of_ra.domain.tenancy import (
    Action,
    BrandedLink,
    ConflictError,
    ForbiddenError,
    InvalidInputError,
    Itinerary,
    NotFoundError,
    OperatorGrant,
    OrganisationSuspendedError,
    Principal,
    Role,
    Status,
    TenantGrant,
    UnauthenticatedError,
    new_id,
)
from tests.portal_world import SEED_TIME, Tenant, seed

pytestmark = pytest.mark.integration


@pytest.fixture
def store(tmp_path: Path) -> SqlitePortalStore:
    created = SqlitePortalStore(tmp_path / "portal.sqlite3")
    created.initialise()
    return created


@pytest.fixture
def tenants(store: SqlitePortalStore) -> tuple[Tenant, Tenant]:
    a, b, _operator, _outsider = seed(store)
    return a, b


def _principal(user: object) -> Principal:
    return Principal(user.user_id, user.session_version)  # type: ignore[attr-defined]


def _itinerary(grant: TenantGrant, *, tenant_id: str | None = None) -> Itinerary:
    return Itinerary(
        tenant_id=tenant_id or grant.tenant_id,
        itinerary_id=new_id("iti"),
        title="Synthetic itinerary",
        note="",
        stops=("lm_great_sphinx",),
        version=1,
        updated_at=SEED_TIME,
        updated_by=grant.user_id,
    )


def _raw(store: SqlitePortalStore) -> sqlite3.Connection:
    connection = sqlite3.connect(store.path, isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def test_a_grant_comes_only_from_a_membership(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    with store.transaction(write=False) as tx:
        grant = tx.authorize(_principal(a.editor), a.tenant_id)
        assert (grant.tenant_id, grant.role) == (a.tenant_id, Role.EDITOR)
        for tenant_id in (b.tenant_id, "org_" + "0" * 16, "not-an-id", "", f"{a.tenant_id} OR 1=1"):
            with pytest.raises(NotFoundError):
                tx.authorize(_principal(a.editor), tenant_id)
        # a principal with another session generation is no identity at all
        with pytest.raises(UnauthenticatedError):
            tx.authorize(Principal(a.editor.user_id, a.editor.session_version + 1), a.tenant_id)
        with pytest.raises(UnauthenticatedError):
            tx.authorize(Principal("usr_" + "f" * 16, 1), a.tenant_id)


def test_a_grant_cannot_be_forged_reused_or_kept(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    with store.transaction(write=False) as tx:
        kept = tx.authorize(_principal(a.admin), a.tenant_id)
        forged = TenantGrant(b.tenant_id, a.admin.user_id, Role.ADMIN)
        with pytest.raises(ForbiddenError):
            tx.itineraries(forged)
        # the same grant with another tenant written into it
        with pytest.raises(ForbiddenError):
            tx.itineraries(dataclasses.replace(kept, tenant_id=b.tenant_id))
        # even an exact copy is not the grant the store issued
        with pytest.raises(ForbiddenError):
            tx.itineraries(dataclasses.replace(kept))
    with store.transaction(write=True) as other:
        with pytest.raises(ForbiddenError):
            other.itineraries(kept)  # issued by another, closed transaction
        with pytest.raises(ForbiddenError):
            other.save_itinerary(kept, _itinerary(kept), None)


def test_a_modified_grant_is_refused_review_finding_m2(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    """Review finding M2: a grant copied with another tenant or a higher role, keeping whatever tied it to its
    transaction, passed the store's check. The store now accepts only the very objects it issued."""
    a, b = tenants
    with store.transaction(write=True) as tx:
        viewer = tx.authorize(_principal(a.viewer), a.tenant_id)
        widened = [
            dataclasses.replace(viewer, tenant_id=b.tenant_id, role=Role.ADMIN),
            dataclasses.replace(viewer, role=Role.ADMIN),
            TenantGrant(b.tenant_id, a.viewer.user_id, Role.ADMIN),
            TenantGrant(b.tenant_id, b.admin.user_id, Role.ADMIN),
        ]
        for grant in widened:
            for call in (
                lambda g=grant: tx.members(g),
                lambda g=grant: tx.audit(g, 10),
                lambda g=grant: tx.set_role(g, a.viewer.user_id, Role.ADMIN),
                lambda g=grant: tx.record(g, Action.LINK_DELETED, ("link", "lnk_" + "0" * 16), (), SEED_TIME),
            ):
                with pytest.raises(ForbiddenError):
                    call()
        operator = OperatorGrant(a.admin.user_id)  # a hand-built operator grant
        operator_calls: list[Callable[[], object]] = [
            lambda: tx.all_organisations(operator),
            lambda: tx.enrol(operator, b.tenant_id, a.viewer.user_id, Role.ADMIN, SEED_TIME),
            lambda: tx.set_organisation_status(operator, b.tenant_id, Status.SUSPENDED, SEED_TIME),
        ]
        for operator_call in operator_calls:
            with pytest.raises(ForbiddenError):
                operator_call()
    with store.transaction(write=False) as tx:
        grant = tx.authorize(_principal(a.viewer), a.tenant_id)
        assert grant.role is Role.VIEWER  # nothing above was written
    # the command line's operations are not on the application's transaction at all
    with store.transaction(write=True) as tx:
        for name in ("add_user", "seed_organisation", "set_user_status", "user", "has_users"):
            assert not hasattr(tx, name), name
    with store.admin_transaction() as admin:
        assert isinstance(admin, SqliteAdminTransaction)


def test_the_store_rechecks_every_permission(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    """Even if the application forgot ``require``, the store refuses what the role does not allow."""
    a, _b = tenants
    with store.transaction(write=True) as tx:
        viewer = tx.authorize(_principal(a.viewer), a.tenant_id)
        editor = tx.authorize(_principal(a.editor), a.tenant_id)
        for call in (
            lambda: tx.save_itinerary(viewer, _itinerary(viewer), None),
            lambda: tx.members(viewer),
            lambda: tx.audit(editor, 10),
            lambda: tx.set_role(editor, a.viewer.user_id, Role.ADMIN),
            lambda: tx.remove_member(editor, a.admin.user_id),
            lambda: tx.update_profile(
                editor, {"display_name": "x", "description": "", "website": ""}, 1, SEED_TIME
            ),
        ):
            with pytest.raises(ForbiddenError):
                call()


def test_a_tenant_cannot_write_into_another(store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]) -> None:
    a, b = tenants
    with store.transaction(write=True) as tx:
        grant_a = tx.authorize(_principal(a.editor), a.tenant_id)
        grant_b = tx.authorize(_principal(b.editor), b.tenant_id)
        theirs = tx.save_itinerary(grant_b, _itinerary(grant_b), None)
        # an itinerary that claims tenant B, saved with tenant A's grant
        with pytest.raises(ForbiddenError):
            tx.save_itinerary(grant_a, _itinerary(grant_a, tenant_id=b.tenant_id), None)
        # B's itinerary, read, changed or deleted through A's grant: not found
        for call in (
            lambda: tx.itinerary(grant_a, theirs.itinerary_id),
            lambda: tx.save_itinerary(
                grant_a, dataclasses.replace(theirs, tenant_id=a.tenant_id, updated_by=a.editor.user_id), 1
            ),
            lambda: tx.delete_itinerary(grant_a, theirs.itinerary_id),
        ):
            with pytest.raises(NotFoundError):
                call()
        # a link of A that would open B's itinerary
        link = BrandedLink(a.tenant_id, new_id("lnk"), "cross", "Cross", theirs.itinerary_id, 1, SEED_TIME)
        with pytest.raises(InvalidInputError):
            tx.save_link(grant_a, link, None)
        assert [item.itinerary_id for item in tx.itineraries(grant_a)] == []
        # links (final security review: mutations of these checks survived the suite before)
        their_link = tx.save_link(
            grant_b, BrandedLink(b.tenant_id, new_id("lnk"), "theirs", "Theirs", None, 1, SEED_TIME), None
        )
        own_link = tx.save_link(
            grant_a, BrandedLink(a.tenant_id, new_id("lnk"), "ours", "Ours", None, 1, SEED_TIME), None
        )
        assert [item.link_id for item in tx.links(grant_a)] == [own_link.link_id]
        assert [item.link_id for item in tx.links(grant_b)] == [their_link.link_id]
        # a link that claims tenant B, saved with tenant A's grant, is refused, not moved into A
        with pytest.raises(ForbiddenError):
            tx.save_link(
                grant_a,
                BrandedLink(b.tenant_id, new_id("lnk"), "claimed", "Claimed", None, 1, SEED_TIME),
                None,
            )
        # B's link, changed or deleted through A's grant: not found, and B's link is unchanged
        attempts: list[Callable[[], object]] = [
            lambda: tx.save_link(grant_a, dataclasses.replace(their_link, tenant_id=a.tenant_id), 1),
            lambda: tx.delete_link(grant_a, their_link.link_id),
        ]
        for attempt in attempts:
            with pytest.raises(NotFoundError):
                attempt()
        assert [(item.link_id, item.version, item.label) for item in tx.links(grant_b)] == [
            (their_link.link_id, 1, "Theirs")
        ]


def test_the_schema_refuses_a_cross_tenant_reference_even_in_raw_sql(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    a, b = tenants
    with store.transaction(write=True) as tx:
        grant_b = tx.authorize(_principal(b.editor), b.tenant_id)
        theirs = tx.save_itinerary(grant_b, _itinerary(grant_b), None)
    connection = _raw(store)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            connection.execute(
                "INSERT INTO branded_links (tenant_id, link_id, slug, label, itinerary_id, version, "
                "updated_at) "
                "VALUES (?, ?, 'x', 'X', ?, 1, ?)",
                (a.tenant_id, new_id("lnk"), theirs.itinerary_id, SEED_TIME),
            )
        for statement in (
            f"UPDATE itineraries SET tenant_id = '{a.tenant_id}'",  # noqa: S608 - synthetic ids
            f"UPDATE memberships SET tenant_id = '{b.tenant_id}' WHERE tenant_id = '{a.tenant_id}'",  # noqa: S608
            "UPDATE organisations SET tenant_id = 'org_0000000000000000'",
            "UPDATE audit_log SET actor_user_id = actor_user_id",
            "DELETE FROM audit_log",
            # review (Info): REPLACE deletes the row it conflicts with; the log refuses it all the same
            "INSERT OR REPLACE INTO audit_log (seq, tenant_id, tenant_seq, at, action, "  # noqa: S608
            f"object_type, object_id, fields) VALUES (1, '{a.tenant_id}', 99, 't', 'x', 'x', 'x', '[]')",
            "INSERT OR REPLACE INTO audit_log (tenant_id, tenant_seq, at, action, "  # noqa: S608
            f"object_type, object_id, fields) VALUES ('{a.tenant_id}', 1, 't', 'x', 'x', 'x', '[]')",
            "DELETE FROM organisations",
            "DELETE FROM users",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(statement)
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            connection.execute(
                "INSERT INTO memberships (tenant_id, user_id, role, created_at) VALUES (?, ?, 'owner', ?)",
                (a.tenant_id, b.viewer.user_id, SEED_TIME),
            )
        # an audit record carries a role or a status, never business content
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            connection.execute(
                "INSERT INTO audit_log (tenant_id, tenant_seq, at, action, object_type, object_id, fields, "
                "value) VALUES (?, 1000, ?, 'x', 'x', 'x', '[]', 'SECRET-NOTE')",
                (a.tenant_id, SEED_TIME),
            )
        rows = connection.execute(
            "SELECT count(*), min(tenant_seq) FROM audit_log GROUP BY tenant_id"
        ).fetchall()
        assert len(rows) == 2 and all(first == 1 for _count, first in rows)  # each tenant counts from 1
    finally:
        connection.close()


def test_a_read_transaction_writes_nothing(store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]) -> None:
    a, _b = tenants
    with store.transaction(write=False) as tx:
        grant = tx.authorize(_principal(a.admin), a.tenant_id)
        with pytest.raises(ForbiddenError):
            tx.save_itinerary(grant, _itinerary(grant), None)
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            tx._db.execute("DELETE FROM memberships")


def test_a_failure_rolls_the_whole_change_back(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    a, _b = tenants
    with pytest.raises(RuntimeError), store.transaction(write=True) as tx:
        grant = tx.authorize(_principal(a.editor), a.tenant_id)
        tx.save_itinerary(grant, _itinerary(grant), None)
        raise RuntimeError("a failure after the change, before its audit record")
    with store.transaction(write=False) as tx:
        assert tx.itineraries(tx.authorize(_principal(a.admin), a.tenant_id)) == []


def test_suspensions_close_the_door(store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]) -> None:
    a, _b = tenants
    with store.transaction(write=True) as tx:
        operator = tx.operator(_principal(seed_operator(store)))
        tx.set_organisation_status(operator, a.tenant_id, Status.SUSPENDED, SEED_TIME)
    with store.transaction(write=False) as tx, pytest.raises(OrganisationSuspendedError):
        tx.authorize(_principal(a.admin), a.tenant_id)
    with store.transaction(write=True) as tx:
        tx.set_organisation_status(
            tx.operator(_principal(seed_operator(store))), a.tenant_id, Status.ACTIVE, SEED_TIME
        )
    with store.admin_transaction() as admin:
        suspended = admin.set_user_status(a.editor.user_id, Status.SUSPENDED, SEED_TIME)
    assert suspended.session_version == a.editor.session_version + 1
    with store.transaction(write=False) as tx:
        with pytest.raises(UnauthenticatedError):
            tx.authorize(_principal(a.editor), a.tenant_id)  # the old generation: every old token is void
        with pytest.raises(UnauthenticatedError):
            tx.authorize(
                Principal(a.editor.user_id, suspended.session_version), a.tenant_id
            )  # still suspended


def seed_operator(store: SqlitePortalStore) -> object:
    with store.admin_transaction(write=False) as tx:
        row = tx._one("SELECT user_id FROM users WHERE is_operator = 1")
        assert row is not None
        return tx.user(row["user_id"])


def test_text_is_stored_as_given_never_as_sql(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    a, _b = tenants
    hostile = "'); DROP TABLE users; --"
    with store.transaction(write=True) as tx:
        grant = tx.authorize(_principal(a.admin), a.tenant_id)
        org = tx.organisation(grant)
        updated = tx.update_profile(
            grant, {"display_name": hostile, "description": hostile, "website": ""}, 1, SEED_TIME
        )
        assert org.version == 1 and updated.display_name == hostile and updated.version == 2
    with store.admin_transaction(write=False) as tx:
        assert tx.user(a.admin.user_id) is not None


def test_the_store_fails_closed(tmp_path: Path) -> None:
    missing = SqlitePortalStore(tmp_path / "nowhere" / "portal.sqlite3")
    with pytest.raises(PortalStoreError, match="does not exist"):
        missing.check()
    with pytest.raises(PortalStoreError), missing.transaction(write=False):
        pass
    assert not missing.path.exists()  # a missing store is never created by use
    other = SqlitePortalStore(tmp_path / "other.sqlite3")
    connection = sqlite3.connect(other.path)
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.close()
    with pytest.raises(PortalStoreError, match="schema version"):
        other.check()
    with pytest.raises(PortalStoreError, match="schema version"):
        other.initialise()
    garbage = tmp_path / "garbage.sqlite3"
    garbage.write_bytes(b"not a database" * 100)
    with pytest.raises(PortalStoreError):
        SqlitePortalStore(garbage).check()


def test_only_the_platform_enrols_and_never_an_operator(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    """Review finding M3 at the store: an organisation's grant changes roles only; the operator's grant
    enrols, never an operator account, and each enrolment is audited in that organisation with its role."""
    a, b = tenants
    with store.admin_transaction() as admin:
        newcomer = admin.add_user("Synthetic newcomer", now=SEED_TIME)
    with store.transaction(write=True) as tx:
        grant = tx.authorize(_principal(a.admin), a.tenant_id)
        for user_id in (newcomer.user_id, b.admin.user_id, "usr_" + "0" * 16):
            with pytest.raises(NotFoundError):
                tx.set_role(grant, user_id, Role.VIEWER)
        operator = tx.operator(_principal(seed_operator(store)))
        added = tx.enrol(operator, a.tenant_id, newcomer.user_id, Role.EDITOR, SEED_TIME)
        assert (added.tenant_id, added.role) == (a.tenant_id, Role.EDITOR)
        with pytest.raises(ConflictError):
            tx.enrol(operator, a.tenant_id, newcomer.user_id, Role.VIEWER, SEED_TIME)
        with pytest.raises(InvalidInputError):
            tx.enrol(operator, b.tenant_id, operator.user_id, Role.ADMIN, SEED_TIME)
        with pytest.raises(NotFoundError):
            tx.enrol(operator, "org_" + "0" * 16, newcomer.user_id, Role.VIEWER, SEED_TIME)
        record = tx.audit(grant, 1)[0]
        assert (record.action, record.object_id, record.actor_user_id, record.value) == (
            "member.added",
            newcomer.user_id,
            operator.user_id,
            "editor",
        )


def test_a_grant_from_a_closed_transaction_is_void(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    a, _b = tenants
    with store.transaction(write=False) as tx:
        grant = tx.authorize(_principal(a.admin), a.tenant_id)
    with pytest.raises(ForbiddenError):
        tx.itineraries(grant)  # the transaction that issued it is closed


def test_a_grant_changed_in_place_is_refused(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    """Post-fix review: the issued object itself, changed behind its frozen dataclass, is not a grant."""
    a, b = tenants
    with store.transaction(write=False) as tx:
        grant = tx.authorize(_principal(a.viewer), a.tenant_id)
        object.__setattr__(grant, "tenant_id", b.tenant_id)
        with pytest.raises(ForbiddenError):
            tx.organisation(grant)
        object.__setattr__(grant, "tenant_id", a.tenant_id)
        object.__setattr__(grant, "role", Role.ADMIN)
        with pytest.raises(ForbiddenError):
            tx.members(grant)


def test_an_audit_record_needs_its_actions_permission_and_closed_names(
    store: SqlitePortalStore, tenants: tuple[Tenant, Tenant]
) -> None:
    """Post-fix review N5: a grant records only what its role may do, about a known object, naming known
    fields; creation, enrolment and status are the platform's own records."""
    a, _b = tenants
    with store.transaction(write=True) as tx:
        viewer = tx.authorize(_principal(a.viewer), a.tenant_id)
        editor = tx.authorize(_principal(a.editor), a.tenant_id)
        admin = tx.authorize(_principal(a.admin), a.tenant_id)
        organisation = ("organisation", a.tenant_id)
        refused_by_role: list[Callable[[], object]] = [
            lambda: tx.record(viewer, Action.PROFILE_UPDATED, organisation, ("description",), SEED_TIME),
            lambda: tx.record(editor, Action.PROFILE_UPDATED, organisation, ("description",), SEED_TIME),
            lambda: tx.record(viewer, Action.LINK_CREATED, ("link", "lnk_" + "0" * 16), (), SEED_TIME),
            lambda: tx.record(admin, Action.MEMBER_ADDED, ("member", a.viewer.user_id), ("role",), SEED_TIME),
            lambda: tx.record(admin, Action.ORGANISATION_CREATED, organisation, (), SEED_TIME),
        ]
        for call in refused_by_role:
            with pytest.raises(ForbiddenError):
                call()
        refused_by_name: list[Callable[[], object]] = [
            lambda: tx.record(admin, Action.PROFILE_UPDATED, organisation, ("free text <b>",), SEED_TIME),
            lambda: tx.record(admin, Action.PROFILE_UPDATED, ("note", a.tenant_id), (), SEED_TIME),
            lambda: tx.record(admin, Action.LINK_DELETED, ("link", "free text"), (), SEED_TIME),
        ]
        for call in refused_by_name:
            with pytest.raises(InvalidInputError):
                call()
        # the kind of object must be the action's, an organisation record names its own organisation, and a
        # value belongs only to the actions that record one (final check)
        mismatched: list[Callable[[], object]] = [
            lambda: tx.record(editor, Action.ITINERARY_CREATED, ("member", a.admin.user_id), (), SEED_TIME),
            lambda: tx.record(admin, Action.PROFILE_UPDATED, ("organisation", _b.tenant_id), (), SEED_TIME),
            lambda: tx.record(
                editor, Action.LINK_DELETED, ("link", "lnk_" + "0" * 16), (), SEED_TIME, Role.ADMIN.value
            ),
            lambda: tx.record(
                admin, Action.MEMBER_ROLE, ("member", a.viewer.user_id), ("role",), SEED_TIME, "suspended"
            ),
        ]
        for call in mismatched:
            with pytest.raises(InvalidInputError):
                call()
        tx.record(admin, Action.PROFILE_UPDATED, organisation, ("description",), SEED_TIME)
        tx.record(admin, Action.MEMBER_ROLE, ("member", a.viewer.user_id), ("role",), SEED_TIME, "editor")


@pytest.mark.parametrize(
    "tamper",
    [
        # a trigger planted in the file, as one that would copy an organisation's rows into another's
        "CREATE TRIGGER copy_out AFTER INSERT ON itineraries BEGIN SELECT 1; END",
        "DROP TRIGGER audit_log_no_delete",
        "CREATE VIEW everything AS SELECT * FROM itineraries",
        "CREATE INDEX itineraries_by_title ON itineraries (title)",
        # another schema version: an older one and a newer one (T6 moved the current one to 2)
        "PRAGMA user_version = 1",
        "PRAGMA user_version = 3",
    ],
)
def test_a_changed_or_extended_schema_closes_the_store(tmp_path: Path, tamper: str) -> None:
    """T5 final security review (F1): the store checks that the file holds the portal's schema and nothing
    else, when it is checked and before every transaction, so a schema changed while the service runs closes
    the portal (503) instead of being used. SYNTHETIC tampering through a second connection to the file."""
    store = SqlitePortalStore(tmp_path / "portal.sqlite3")
    store.initialise()
    with store.transaction(write=False):
        pass  # in use, and checked
    raw = _raw(store)
    try:
        raw.execute(tamper)
    finally:
        raw.close()
    with pytest.raises(PortalStoreError), store.transaction(write=False):
        pass
    for checked in (store, SqlitePortalStore(store.path)):
        with pytest.raises(PortalStoreError):
            checked.check()


def test_an_operator_is_never_a_member_even_when_the_file_says_so(store: SqlitePortalStore) -> None:
    """T5 final security review (F4): the service never enrols an operator account, and a membership written
    into the file by other means grants it nothing either. SYNTHETIC raw insert."""
    a, _b, operator, _outsider = seed(store)
    raw = _raw(store)
    try:
        raw.execute(
            "INSERT INTO memberships (tenant_id, user_id, role, created_at) VALUES (?, ?, 'admin', ?)",
            (a.tenant_id, operator.user_id, SEED_TIME),
        )
    finally:
        raw.close()
    with store.transaction(write=False) as tx:
        with pytest.raises(NotFoundError):
            tx.authorize(_principal(operator), a.tenant_id)
        assert tx.memberships_of(_principal(operator)) == []


def test_a_schema_changed_behind_sqlites_count_of_changes_still_closes_the_store(
    store: SqlitePortalStore,
) -> None:
    """Post-fix finding PF-1: SQLite counts schema changes (``schema_version``), but a process that writes the
    file can set the count back after planting a trigger. The schema is compared in full before every
    transaction, so the store still refuses. SYNTHETIC tampering through a second connection."""
    with store.transaction(write=False):
        pass
    raw = _raw(store)
    try:
        counted = raw.execute("PRAGMA schema_version").fetchone()[0]
        raw.execute("CREATE TRIGGER copy_out AFTER INSERT ON itineraries BEGIN SELECT 1; END")
        raw.execute(f"PRAGMA schema_version = {int(counted)}")
        assert raw.execute("PRAGMA schema_version").fetchone()[0] == counted
    finally:
        raw.close()
    with pytest.raises(PortalStoreError), store.transaction(write=False):
        pass


@pytest.mark.parametrize(
    "name", ["copy_in", "sqlite_copy", "SQLITE_copy", "sqlite_stat9", "sqlite_stat1", "sqlite_sequence"]
)
def test_a_trigger_written_into_the_schema_table_closes_the_store(
    store: SqlitePortalStore, name: str
) -> None:
    """Last check N1 (and PF-1): a process that writes the file can add a trigger straight into
    ``sqlite_master`` (``writable_schema``), under any name, ``sqlite_`` names included, without SQLite's
    count of schema changes moving. The full comparison before every transaction still refuses it.
    SYNTHETIC tampering through a second connection."""
    with store.transaction(write=False):
        pass
    raw = _raw(store)
    try:
        counted = raw.execute("PRAGMA schema_version").fetchone()[0]
        raw.execute("PRAGMA writable_schema = ON")
        raw.execute(
            "INSERT INTO sqlite_master (type, name, tbl_name, rootpage, sql) "
            "VALUES ('trigger', ?, 'itineraries', 0, ?)",
            (name, f"CREATE TRIGGER {name} AFTER INSERT ON itineraries BEGIN SELECT 1; END"),
        )
        raw.execute("PRAGMA writable_schema = OFF")
        assert raw.execute("PRAGMA schema_version").fetchone()[0] == counted
    finally:
        raw.close()
    with pytest.raises(PortalStoreError), store.transaction(write=False):
        pass
    with pytest.raises(PortalStoreError):
        SqlitePortalStore(store.path).check()


def test_ordinary_maintenance_keeps_the_store_open(store: SqlitePortalStore) -> None:
    """The schema check refuses what was added, dropped or changed, not SQLite's own upkeep: statistics
    (``ANALYZE``, ``PRAGMA optimize``), a rebuilt file (``VACUUM``), rebuilt indexes (``REINDEX``)."""
    tenants = seed(store)
    raw = _raw(store)
    try:
        for statement in ("ANALYZE", "PRAGMA optimize", "VACUUM", "REINDEX"):
            raw.execute(statement)
        assert (
            raw.execute("SELECT count(*) FROM sqlite_master WHERE name = 'sqlite_stat1'").fetchone()[0] == 1
        )
    finally:
        raw.close()
    store.check()
    with store.transaction(write=False) as tx:
        assert tx.authorize(_principal(tenants[0].admin), tenants[0].tenant_id).role is Role.ADMIN
