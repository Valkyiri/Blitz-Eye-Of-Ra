"""The partner portal's store: SQLite through the standard library (tourism product T5, D-044).

No new dependency: ``sqlite3`` ships with Python. Tenancy is enforced here, in the persistence layer, and not
only by the application above it:

- **Grants.** Tenant data is reached only through a ``TenantGrant`` that this transaction issued after it
  found an active user with the token's session generation and that user's membership of an active
  organisation.
  Every method re-checks the grant and the permission it needs: the grant must be one of the very objects
  this open transaction issued (compared by identity, so a hand-built grant or a modified copy is refused,
  review finding M2), and every statement on tenant data is filtered by the grant's tenant. The command-line
  operations (users, the synthetic seed, account status) live on a separate ``SqliteAdminTransaction`` that
  no HTTP route receives.
- **Constraints.** Every tenant-owned row carries ``tenant_id``; a branded link's itinerary is a composite
  foreign key ``(tenant_id, itinerary_id)``, so a link cannot point at another tenant's itinerary even if a
  bug asked it to; identifiers and tenant keys are immutable (triggers); organisations and users are never
  deleted (deactivated instead); the audit log is append-only (triggers refuse ``UPDATE``, ``DELETE`` and an
  insert that would replace a record). Each organisation's audit records are numbered from 1 by their own
  sequence (``tenant_seq``); the global ``seq`` only orders them internally and is never shown, so a tenant
  cannot count another tenant's changes (review finding M1).
- **Transactions.** A write runs in ``BEGIN IMMEDIATE``: writers are serialised, and the membership is read
  inside the same transaction as the change, so a revocation that committed first is always seen. Reads run
  in a read-only transaction (``PRAGMA query_only``) over a consistent snapshot (WAL journal).
- **Row-level security.** SQLite has none. PostgreSQL row-level security would be the production equivalent
  (a policy on ``tenant_id = current_setting('app.tenant')``); it needs a database server and a dependency,
  which T5 does not authorise (D-044). The grant check above is the boundary here, and the tests attack it.

Schema version 2 (``PRAGMA user_version``; tourism product T6). Version 2 adds two tables and alters none of
version 1's: ``guides`` (a branded link's approval for the local preview, with its random code) and
``guest_counts`` (one number per guide, day, event, place and origin, with the last day it is kept;
nothing about a person). Only
``initialise`` (``eye-of-ra portal-init``) upgrades a version 1 file, after checking that it holds exactly
version 1's schema; the service refuses it. A file with another version, or an SQLite older than 3.38 (JSON
functions and STRICT tables), is refused: the store fails closed.

Guests (T6) reach the store through ``SqliteGuestTransaction`` only: it has no grant and no tenant method,
reads the public view of a guide in the local preview by its code, and adds one to that guide's figures.
"""

from __future__ import annotations

import functools
import hashlib
import hmac
import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from eye_of_ra.domain.guest_guides import (
    MAX_DAILY_COUNT,
    MAX_FIGURE_ROWS,
    SUPPRESS_BELOW,
    CountSource,
    Figure,
    GuestEvent,
    GuestGuide,
    Guide,
    GuideStatus,
    GuideUnavailableError,
    is_code,
    kept_from,
    kept_until,
    new_code,
)
from eye_of_ra.domain.tenancy import (
    ACTION_OBJECTS,
    ACTION_VALUES,
    ALREADY_MEMBER,
    AUDIT_FIELDS,
    AUDIT_VALUES,
    EDIT_CONFLICT,
    GUIDE_EXISTS,
    ITINERARY_ID,
    LIMIT_REACHED,
    LINK_ID,
    MAX_ITINERARIES,
    MAX_LINKS,
    MAX_MEMBERS,
    MEMBER_ACTIONS,
    NO_ITINERARY,
    NOT_APPROVED,
    SLUG_TAKEN,
    TENANT_ID,
    USER_ID,
    Action,
    AuditRecord,
    BrandedLink,
    ConflictError,
    ForbiddenError,
    InvalidInputError,
    Itinerary,
    Member,
    NotFoundError,
    OperatorGrant,
    Organisation,
    OrganisationSuspendedError,
    Permission,
    Principal,
    Role,
    Status,
    TenantGrant,
    UnauthenticatedError,
    User,
    clean_name,
    ensure_admin_remains,
    is_id,
    new_id,
    require,
)

SCHEMA_VERSION: Final = 2
MIN_SQLITE: Final = (3, 38, 0)
BUSY_TIMEOUT_MS: Final = 5000

_HEX_ID = "length({c}) = 20 AND substr({c}, 1, 4) = '{p}_' AND NOT substr({c}, 5) GLOB '*[^0-9a-f]*'"


def _id_check(column: str, prefix: str) -> str:
    return _HEX_ID.format(c=column, p=prefix)


_SCHEMA_V1: Final = f"""
CREATE TABLE users (
  user_id TEXT PRIMARY KEY CHECK ({_id_check("user_id", "usr")}),
  display_name TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 80),
  status TEXT NOT NULL CHECK (status IN ('active', 'suspended')),
  session_version INTEGER NOT NULL CHECK (session_version >= 1),
  is_operator INTEGER NOT NULL CHECK (is_operator IN (0, 1)),
  created_at TEXT NOT NULL
) STRICT;
CREATE TRIGGER users_never_deleted BEFORE DELETE ON users
BEGIN SELECT RAISE(ABORT, 'users are suspended, never deleted'); END;
CREATE TRIGGER users_id_immutable BEFORE UPDATE OF user_id ON users
BEGIN SELECT RAISE(ABORT, 'identifiers are immutable'); END;

CREATE TABLE organisations (
  tenant_id TEXT PRIMARY KEY CHECK ({_id_check("tenant_id", "org")}),
  display_name TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 80),
  description TEXT NOT NULL CHECK (length(description) <= 500),
  website TEXT NOT NULL CHECK (length(website) <= 200),
  status TEXT NOT NULL CHECK (status IN ('active', 'suspended')),
  version INTEGER NOT NULL CHECK (version >= 1),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
) STRICT;
CREATE TRIGGER organisations_never_deleted BEFORE DELETE ON organisations
BEGIN SELECT RAISE(ABORT, 'organisations are suspended, never deleted'); END;
CREATE TRIGGER organisations_tenant_immutable BEFORE UPDATE OF tenant_id ON organisations
BEGIN SELECT RAISE(ABORT, 'identifiers are immutable'); END;

CREATE TABLE memberships (
  tenant_id TEXT NOT NULL REFERENCES organisations (tenant_id),
  user_id TEXT NOT NULL REFERENCES users (user_id),
  role TEXT NOT NULL CHECK (role IN ('admin', 'editor', 'viewer')),
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, user_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX memberships_by_user ON memberships (user_id);
CREATE TRIGGER memberships_keys_immutable BEFORE UPDATE OF tenant_id, user_id ON memberships
BEGIN SELECT RAISE(ABORT, 'identifiers are immutable'); END;

CREATE TABLE itineraries (
  tenant_id TEXT NOT NULL REFERENCES organisations (tenant_id),
  itinerary_id TEXT NOT NULL UNIQUE CHECK ({_id_check("itinerary_id", "iti")}),
  title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 80),
  note TEXT NOT NULL CHECK (length(note) <= 500),
  stops TEXT NOT NULL CHECK (
    json_valid(stops) AND json_type(stops) = 'array' AND json_array_length(stops) BETWEEN 1 AND 20
  ),
  version INTEGER NOT NULL CHECK (version >= 1),
  updated_at TEXT NOT NULL,
  updated_by TEXT NOT NULL REFERENCES users (user_id),
  PRIMARY KEY (tenant_id, itinerary_id)
) STRICT;
CREATE TRIGGER itineraries_keys_immutable BEFORE UPDATE OF tenant_id, itinerary_id ON itineraries
BEGIN SELECT RAISE(ABORT, 'identifiers are immutable'); END;

CREATE TABLE branded_links (
  tenant_id TEXT NOT NULL REFERENCES organisations (tenant_id),
  link_id TEXT NOT NULL UNIQUE CHECK ({_id_check("link_id", "lnk")}),
  slug TEXT NOT NULL CHECK (
    length(slug) BETWEEN 1 AND 40 AND NOT slug GLOB '*[^a-z0-9-]*' AND slug NOT GLOB '-*'
    AND slug NOT GLOB '*-'
  ),
  label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 80),
  itinerary_id TEXT,
  version INTEGER NOT NULL CHECK (version >= 1),
  updated_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, link_id),
  UNIQUE (tenant_id, slug),
  FOREIGN KEY (tenant_id, itinerary_id) REFERENCES itineraries (tenant_id, itinerary_id)
) STRICT;
CREATE TRIGGER branded_links_keys_immutable BEFORE UPDATE OF tenant_id, link_id ON branded_links
BEGIN SELECT RAISE(ABORT, 'identifiers are immutable'); END;

CREATE TABLE audit_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL REFERENCES organisations (tenant_id),
  tenant_seq INTEGER NOT NULL CHECK (tenant_seq >= 1),
  at TEXT NOT NULL,
  actor_user_id TEXT REFERENCES users (user_id),
  action TEXT NOT NULL,
  object_type TEXT NOT NULL,
  object_id TEXT NOT NULL,
  fields TEXT NOT NULL CHECK (json_valid(fields) AND json_type(fields) = 'array'),
  value TEXT CHECK (value IS NULL OR value IN ('admin', 'editor', 'viewer', 'active', 'suspended')),
  UNIQUE (tenant_id, tenant_seq)
) STRICT;
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
CREATE TRIGGER audit_log_no_replace BEFORE INSERT ON audit_log
WHEN EXISTS (
  SELECT 1 FROM audit_log
  WHERE seq = NEW.seq OR (tenant_id = NEW.tenant_id AND tenant_seq = NEW.tenant_seq)
)
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
"""  # noqa: S608 - constants of this module only: no value is formatted into the schema

_SCHEMA_GUIDES: Final = f"""
CREATE TABLE guides (
  tenant_id TEXT NOT NULL,
  link_id TEXT NOT NULL,
  code TEXT NOT NULL UNIQUE CHECK (length(code) = 26 AND NOT code GLOB '*[^a-z2-7]*'),
  state TEXT NOT NULL CHECK (state IN ('preview', 'disabled')),
  link_version INTEGER NOT NULL CHECK (link_version >= 1),
  itinerary_id TEXT NOT NULL CHECK ({_id_check("itinerary_id", "iti")}),
  itinerary_version INTEGER NOT NULL CHECK (itinerary_version >= 1),
  version INTEGER NOT NULL CHECK (version >= 1),
  approved_by TEXT NOT NULL REFERENCES users (user_id),
  approved_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, link_id),
  FOREIGN KEY (tenant_id, link_id) REFERENCES branded_links (tenant_id, link_id) ON DELETE CASCADE
) STRICT;
CREATE TRIGGER guides_keys_immutable BEFORE UPDATE OF tenant_id, link_id, code ON guides
BEGIN SELECT RAISE(ABORT, 'identifiers are immutable'); END;

CREATE TABLE guest_counts (
  tenant_id TEXT NOT NULL,
  link_id TEXT NOT NULL,
  day TEXT NOT NULL CHECK (
    length(day) = 10 AND day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
  ),
  event TEXT NOT NULL CHECK (event IN ('opened', 'landmark_viewed')),
  landmark_id TEXT NOT NULL CHECK (
    (event = 'opened' AND landmark_id = '')
    OR (event = 'landmark_viewed' AND length(landmark_id) BETWEEN 4 AND 83
        AND substr(landmark_id, 1, 3) = 'lm_' AND NOT substr(landmark_id, 4) GLOB '*[^a-z0-9_]*')
  ),
  source TEXT NOT NULL CHECK (source IN ('synthetic', 'local_preview')),
  count INTEGER NOT NULL CHECK (count BETWEEN 1 AND {MAX_DAILY_COUNT}),
  keep_until TEXT NOT NULL CHECK (
    length(keep_until) = 10 AND keep_until GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
    AND keep_until >= day
  ),
  PRIMARY KEY (tenant_id, link_id, day, event, landmark_id, source),
  FOREIGN KEY (tenant_id, link_id) REFERENCES guides (tenant_id, link_id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;
CREATE INDEX guest_counts_by_day ON guest_counts (day);
"""
"""Schema version 2 (tourism product T6): added after version 1's statements, which it does not alter."""

SCHEMA: Final = _SCHEMA_V1 + _SCHEMA_GUIDES
_UPGRADE_FROM_V1: Final = f"BEGIN IMMEDIATE;\n{_SCHEMA_GUIDES}\nPRAGMA user_version = 2;\nCOMMIT;"
"""Version 1 to 2: the two tables of T6, in one transaction (constants only)."""


class PortalStoreError(RuntimeError):
    """The store cannot be used: missing file, another schema version, a failed integrity check, or an
    SQLite too old for the schema. The portal stays closed."""


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sqlite_ok() -> bool:
    return sqlite3.sqlite_version_info >= MIN_SQLITE


_SQLITE_OWN_TABLES: Final = frozenset(
    {"sqlite_sequence", "sqlite_stat1", "sqlite_stat2", "sqlite_stat3", "sqlite_stat4"}
)
"""Tables SQLite itself adds (``ANALYZE``, ``AUTOINCREMENT``): the only rows left out of the comparison."""


def _schema_of(connection: sqlite3.Connection) -> frozenset[tuple[str, str, str, str]]:
    """Every table, index, trigger and view of a database, with the statement that made it. Only SQLite's own
    statistics tables are left out, and only as tables: a trigger or a view under such a name, or any other
    ``sqlite_`` name, counts (T5 final security review, last check N1: a trigger named ``sqlite_copy``
    written into the file was left out and ran)."""
    rows = connection.execute("SELECT type, name, tbl_name, sql FROM sqlite_master").fetchall()
    return frozenset(
        (row[0], row[1], row[2], row[3] or "")
        for row in rows
        if not (row[0] == "table" and row[1] in _SQLITE_OWN_TABLES and row[2] == row[1])
    )


def _built(script: str) -> frozenset[tuple[str, str, str, str]]:
    memory = sqlite3.connect(":memory:")
    try:
        memory.executescript(script)
        return _schema_of(memory)
    finally:
        memory.close()


@functools.cache
def _portal_schema() -> frozenset[tuple[str, str, str, str]]:
    """The schema ``initialise`` creates, built in memory from the same statements."""
    return _built(SCHEMA)


@functools.cache
def _version_1_schema() -> frozenset[tuple[str, str, str, str]]:
    """Tourism product T5's schema: the only one ``initialise`` upgrades."""
    return _built(_SCHEMA_V1)


def schema_problem(connection: sqlite3.Connection) -> str | None:
    """Why a database is not this version of the portal's schema and nothing else, or ``None``: the same
    comparison every transaction makes (used by backups, restores and checks, tourism product T7)."""
    if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        return f"the store does not have schema version {SCHEMA_VERSION}"
    if _schema_of(connection) != _portal_schema():
        return "the portal store's schema has been changed or extended"
    return None


def _open(path: Path, *, create: bool = False) -> sqlite3.Connection:
    """A connection to the file; only ``initialise`` may create it (``mode=rwc``). Anywhere else a missing
    file is an error, never a new empty store."""
    uri = f"{path.resolve().as_uri()}?mode={'rwc' if create else 'rw'}"
    connection = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA trusted_schema = OFF")
    # deleted rows (expired guest figures, removed members and content) are overwritten, not left in free
    # pages of the file (T6 review F2); the write-ahead log keeps them until its next checkpoint
    connection.execute("PRAGMA secure_delete = ON")
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return connection


class SqlitePortalStore:
    """``PortalStore`` on one SQLite file. ``initialise`` creates the schema in an empty file; ``check``
    verifies the version and the file's integrity; every request opens its own short transaction."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    @staticmethod
    def _check_schema(connection: sqlite3.Connection) -> None:
        """Fails closed unless the file holds this version of the portal's schema and nothing else: a trigger
        dropped, changed or added (one that would copy rows between organisations), a view, a table or an
        index that ``initialise`` did not create (T5 final security review). Compared in full every time, a
        fraction of a millisecond: SQLite's own count of schema changes can be set back by a process that
        writes the file (post-fix finding PF-1)."""
        if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise PortalStoreError(f"the store does not have schema version {SCHEMA_VERSION}")
        if _schema_of(connection) != _portal_schema():
            raise PortalStoreError("the portal store's schema has been changed or extended")

    @property
    def path(self) -> Path:
        return self._path

    def initialise(self) -> None:
        """Creates the schema in an empty file, or upgrades a version 1 file that holds exactly version 1's
        schema (tourism product T6 adds two tables and changes none). Anything else is refused."""
        if not _sqlite_ok():
            raise PortalStoreError("this SQLite is older than the portal's schema needs")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        connection = _open(self._path, create=True)
        try:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.executescript(
                    f"BEGIN IMMEDIATE;\n{SCHEMA}\nPRAGMA user_version = {SCHEMA_VERSION};\nCOMMIT;"
                )
            elif version == 1:
                if _schema_of(connection) != _version_1_schema():
                    raise PortalStoreError("the version 1 store's schema was changed; it is not upgraded")
                connection.executescript(_UPGRADE_FROM_V1)
            elif version != SCHEMA_VERSION:
                raise PortalStoreError(f"the store has schema version {version}, not {SCHEMA_VERSION}")
        finally:
            connection.close()
        self.check()

    def check(self) -> None:
        """Fails closed unless the file exists with this schema version and passes SQLite's checks."""
        if not _sqlite_ok():
            raise PortalStoreError("this SQLite is older than the portal's schema needs")
        if not self._path.is_file():
            raise PortalStoreError("the portal store does not exist; run eye-of-ra portal-init")
        connection = _open(self._path)
        try:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                raise PortalStoreError(f"the store has schema version {version}, not {SCHEMA_VERSION}")
            self._check_schema(connection)
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise PortalStoreError("the portal store failed its integrity check")
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise PortalStoreError("the portal store holds a broken reference")
        except sqlite3.DatabaseError as exc:
            raise PortalStoreError(f"the portal store cannot be read ({type(exc).__name__})") from exc
        finally:
            connection.close()

    @contextmanager
    def transaction(self, *, write: bool) -> Iterator[SqliteTransaction]:
        """A transaction for the application: tenant data through grants only."""
        with self._transaction(SqliteTransaction, write=write) as transaction:
            yield transaction

    @contextmanager
    def admin_transaction(self, *, write: bool = True) -> Iterator[SqliteAdminTransaction]:
        """A transaction for the command line only (development users, the synthetic seed, account status):
        no HTTP route is given one (review finding M2)."""
        with self._transaction(SqliteAdminTransaction, write=write) as transaction:
            yield transaction

    @contextmanager
    def guest_transaction(self, *, write: bool) -> Iterator[SqliteGuestTransaction]:
        """A guest's transaction (tourism product T6): a guide's public view and its counts, nothing else."""
        with self._transaction(SqliteGuestTransaction, write=write) as transaction:
            yield transaction

    @contextmanager
    def _transaction[T: _Transaction](self, kind: type[T], *, write: bool) -> Iterator[T]:
        try:
            connection = _open(self._path)
        except sqlite3.Error as exc:
            raise PortalStoreError(f"the portal store cannot be opened ({type(exc).__name__})") from exc
        transaction = kind(connection, write=write)
        try:
            if not write:
                connection.execute("PRAGMA query_only = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                # a schema changed while the service runs closes the portal (T5 final security review)
                self._check_schema(connection)
            except sqlite3.DatabaseError as exc:
                raise PortalStoreError(f"the portal store cannot be read ({type(exc).__name__})") from exc
            try:
                yield transaction
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT" if write else "ROLLBACK")
        finally:
            transaction.close()
            connection.close()


class _Transaction:
    """What every kind of transaction has: its connection, whether it may write, and whether it is open."""

    def __init__(self, connection: sqlite3.Connection, *, write: bool) -> None:
        self._db = connection
        self._write = write
        self._open = True

    def close(self) -> None:
        self._open = False

    def _writable(self) -> None:
        if not self._open or not self._write:
            raise ForbiddenError("read-only transaction")

    def _one(self, sql: str, *values: Any) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self._db.execute(sql, values).fetchone()
        return row

    def _all(self, sql: str, *values: Any) -> list[sqlite3.Row]:
        return list(self._db.execute(sql, values).fetchall())

    def _purge_counts(self, today: str, kept_days: int) -> int:
        """Deletes every organisation's figures that are past the last day they were written to be kept, or
        older than the retention period now set (tourism product T6): they are gone, not hidden. Returns how
        many rows were deleted, nothing about them."""
        self._writable()
        return int(
            self._db.execute(
                "DELETE FROM guest_counts WHERE keep_until < ? OR day < ?",
                (today, kept_from(today, kept_days)),
            ).rowcount
        )

    def _add_count(
        self,
        tenant_id: str,
        link_id: str,
        day: str,
        event: GuestEvent,
        landmark_id: str | None,
        source: CountSource,
        number: int,
        kept_days: int,
    ) -> bool:
        """Adds to a figure; its last day kept is fixed by the first write and only ever brought forward."""
        return bool(
            self._db.execute(
                "INSERT INTO guest_counts (tenant_id, link_id, day, event, landmark_id, source, count, "
                "keep_until) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (tenant_id, link_id, day, event, landmark_id, source) "
                "DO UPDATE SET count = min(count + excluded.count, ?), "
                "keep_until = min(keep_until, excluded.keep_until) WHERE count < ?",
                (
                    tenant_id,
                    link_id,
                    day,
                    event.value,
                    landmark_id or "",
                    source.value,
                    number,
                    kept_until(day, kept_days),
                    MAX_DAILY_COUNT,
                    MAX_DAILY_COUNT,
                ),
            ).rowcount
            == 1
        )


class SqliteTransaction(_Transaction):
    """One transaction (``PortalTransaction``). Its grants are valid only while it is open."""

    def __init__(self, connection: sqlite3.Connection, *, write: bool) -> None:
        super().__init__(connection, write=write)
        self._issued: list[tuple[TenantGrant | OperatorGrant, tuple[object, ...]]] = []

    def close(self) -> None:
        super().close()
        self._issued.clear()

    # ----- grants -------------------------------------------------------------------------------------

    def _issue[G: (TenantGrant, OperatorGrant)](self, grant: G) -> G:
        self._issued.append((grant, _fields_of(grant)))
        return grant

    def _held(self, grant: object) -> bool:
        """Whether ``grant`` is one of the objects this open transaction issued, still holding the fields it
        was issued with: equality is not enough (a copy with the same fields, or with a different tenant or
        role, is not a grant; review finding M2), and neither is the issued object changed in place behind
        its frozen dataclass (post-fix review)."""
        return self._open and any(
            issued is grant and fields == _fields_of(grant) for issued, fields in self._issued
        )

    def _tenant(self, grant: TenantGrant, permission: Permission, *, writes: bool = False) -> str:
        if not isinstance(grant, TenantGrant) or not self._held(grant):
            raise ForbiddenError("grant")
        if writes and not self._write:
            raise ForbiddenError("read-only transaction")
        require(grant, permission)
        return grant.tenant_id

    def _operator(self, grant: OperatorGrant, *, writes: bool = False) -> None:
        if not isinstance(grant, OperatorGrant) or not self._held(grant):
            raise ForbiddenError("grant")
        if writes and not self._write:
            raise ForbiddenError("read-only transaction")

    def _user(self, user_id: str) -> User | None:
        if not is_id(USER_ID, user_id):
            return None
        row = self._one("SELECT * FROM users WHERE user_id = ?", user_id)
        return None if row is None else _user(row)

    def authenticated_user(self, principal: Principal) -> User:
        """The token's user, active and at the token's session generation; anything else is no identity."""
        user = self._user(principal.user_id)
        if (
            user is None
            or user.status is not Status.ACTIVE
            or user.session_version != principal.session_version
        ):
            raise UnauthenticatedError("user")
        return user

    def authorize(self, principal: Principal, tenant_id: str) -> TenantGrant:
        user = self.authenticated_user(principal)
        # an operator account is never a member: a membership found for one (written into the file by other
        # means) grants nothing (T5 final security review)
        if user.is_operator or not is_id(TENANT_ID, tenant_id):
            raise NotFoundError("organisation")
        row = self._one(
            "SELECT m.role, o.status FROM memberships AS m "
            "JOIN organisations AS o ON o.tenant_id = m.tenant_id "
            "WHERE m.tenant_id = ? AND m.user_id = ?",
            tenant_id,
            user.user_id,
        )
        if row is None:
            raise NotFoundError("organisation")
        if row["status"] != Status.ACTIVE.value:
            raise OrganisationSuspendedError(tenant_id)
        return self._issue(TenantGrant(tenant_id=tenant_id, user_id=user.user_id, role=Role(row["role"])))

    def operator(self, principal: Principal) -> OperatorGrant:
        user = self.authenticated_user(principal)
        if not user.is_operator:
            raise ForbiddenError("operator")
        return self._issue(OperatorGrant(user_id=user.user_id))

    # ----- a user's own view --------------------------------------------------------------------------

    def memberships_of(self, principal: Principal) -> list[tuple[Organisation, Role]]:
        user = self.authenticated_user(principal)
        if user.is_operator:
            return []
        rows = self._all(
            "SELECT o.*, m.role FROM memberships AS m JOIN organisations AS o ON o.tenant_id = m.tenant_id "
            "WHERE m.user_id = ? ORDER BY o.display_name, o.tenant_id",
            user.user_id,
        )
        return [(_organisation(row), Role(row["role"])) for row in rows]

    # ----- the organisation and its members -----------------------------------------------------------

    def organisation(self, grant: TenantGrant) -> Organisation:
        tenant = self._tenant(grant, Permission.VIEW_ORGANISATION)
        row = self._one("SELECT * FROM organisations WHERE tenant_id = ?", tenant)
        if row is None:
            raise NotFoundError("organisation")
        return _organisation(row)

    def update_profile(
        self, grant: TenantGrant, values: dict[str, str], expected_version: int, now: str
    ) -> Organisation:
        tenant = self._tenant(grant, Permission.EDIT_PROFILE, writes=True)
        changed = self._db.execute(
            "UPDATE organisations SET display_name = ?, description = ?, website = ?, version = version + 1, "
            "updated_at = ? WHERE tenant_id = ? AND version = ?",
            (values["display_name"], values["description"], values["website"], now, tenant, expected_version),
        ).rowcount
        if changed != 1:
            raise ConflictError(EDIT_CONFLICT)
        return self.organisation(grant)

    def members(self, grant: TenantGrant) -> list[Member]:
        tenant = self._tenant(grant, Permission.VIEW_MEMBERS)
        return [_member(row) for row in self._members(tenant)]

    def _members(self, tenant: str) -> list[sqlite3.Row]:
        return self._all(
            "SELECT m.tenant_id, m.user_id, u.display_name, m.role, m.created_at, u.status AS user_status "
            "FROM memberships AS m JOIN users AS u ON u.user_id = m.user_id WHERE m.tenant_id = ? "
            "ORDER BY u.display_name, m.user_id",
            tenant,
        )

    def set_role(self, grant: TenantGrant, user_id: str, role: Role) -> Member:
        """Changes the role of a member of the grant's organisation. Only the platform enrols a user
        (``enrol``): a user who is not already a member is "not found", whether or not the user exists, so
        an organisation can neither add people without the platform nor learn which users exist (review
        finding M3)."""
        tenant = self._tenant(grant, Permission.MANAGE_MEMBERS, writes=True)
        current = [_member(row) for row in self._members(tenant)]
        existing = next((member for member in current if member.user_id == user_id), None)
        if existing is None:
            raise NotFoundError("member")
        if existing.role is role:
            raise ConflictError(ALREADY_MEMBER)
        ensure_admin_remains(current, user_id, role)
        self._db.execute(
            "UPDATE memberships SET role = ? WHERE tenant_id = ? AND user_id = ?",
            (role.value, tenant, user_id),
        )
        row = next(row for row in self._members(tenant) if row["user_id"] == user_id)
        return _member(row)

    def remove_member(self, grant: TenantGrant, user_id: str) -> None:
        tenant = self._tenant(grant, Permission.MANAGE_MEMBERS, writes=True)
        current = [_member(row) for row in self._members(tenant)]
        if not any(member.user_id == user_id for member in current):
            raise NotFoundError("member")
        ensure_admin_remains(current, user_id, None)
        self._db.execute("DELETE FROM memberships WHERE tenant_id = ? AND user_id = ?", (tenant, user_id))

    # ----- curated itineraries ------------------------------------------------------------------------

    def itineraries(self, grant: TenantGrant) -> list[Itinerary]:
        tenant = self._tenant(grant, Permission.VIEW_CONTENT)
        rows = self._all(
            "SELECT * FROM itineraries WHERE tenant_id = ? ORDER BY updated_at DESC, itinerary_id", tenant
        )
        return [_itinerary(row) for row in rows]

    def itinerary(self, grant: TenantGrant, itinerary_id: str) -> Itinerary:
        tenant = self._tenant(grant, Permission.VIEW_CONTENT)
        if not is_id(ITINERARY_ID, itinerary_id):
            raise NotFoundError("itinerary")
        row = self._one(
            "SELECT * FROM itineraries WHERE tenant_id = ? AND itinerary_id = ?", tenant, itinerary_id
        )
        if row is None:
            raise NotFoundError("itinerary")
        return _itinerary(row)

    def save_itinerary(
        self, grant: TenantGrant, itinerary: Itinerary, expected_version: int | None
    ) -> Itinerary:
        tenant = self._tenant(grant, Permission.EDIT_CONTENT, writes=True)
        if itinerary.tenant_id != tenant or itinerary.updated_by != grant.user_id:
            raise ForbiddenError("tenant")
        stops = json.dumps(list(itinerary.stops))
        if expected_version is None:
            count = self._one("SELECT count(*) FROM itineraries WHERE tenant_id = ?", tenant)
            if count is not None and count[0] >= MAX_ITINERARIES:
                raise ConflictError(LIMIT_REACHED)
            self._db.execute(
                "INSERT INTO itineraries (tenant_id, itinerary_id, title, note, stops, version, updated_at, "
                "updated_by) VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
                (
                    tenant,
                    itinerary.itinerary_id,
                    itinerary.title,
                    itinerary.note,
                    stops,
                    itinerary.updated_at,
                    grant.user_id,
                ),
            )
        else:
            self.itinerary(grant, itinerary.itinerary_id)
            changed = self._db.execute(
                "UPDATE itineraries SET title = ?, note = ?, stops = ?, version = version + 1, "
                "updated_at = ?, updated_by = ? WHERE tenant_id = ? AND itinerary_id = ? AND version = ?",
                (
                    itinerary.title,
                    itinerary.note,
                    stops,
                    itinerary.updated_at,
                    grant.user_id,
                    tenant,
                    itinerary.itinerary_id,
                    expected_version,
                ),
            ).rowcount
            if changed != 1:
                raise ConflictError(EDIT_CONFLICT)
        return self.itinerary(grant, itinerary.itinerary_id)

    def delete_itinerary(self, grant: TenantGrant, itinerary_id: str) -> list[str]:
        """Deletes the itinerary and detaches the tenant's links that opened it; returns those links."""
        tenant = self._tenant(grant, Permission.EDIT_CONTENT, writes=True)
        self.itinerary(grant, itinerary_id)
        detached = [
            row["link_id"]
            for row in self._all(
                "SELECT link_id FROM branded_links WHERE tenant_id = ? AND itinerary_id = ? ORDER BY link_id",
                tenant,
                itinerary_id,
            )
        ]
        self._db.execute(
            "UPDATE branded_links SET itinerary_id = NULL, version = version + 1 "
            "WHERE tenant_id = ? AND itinerary_id = ?",
            (tenant, itinerary_id),
        )
        self._db.execute(
            "DELETE FROM itineraries WHERE tenant_id = ? AND itinerary_id = ?", (tenant, itinerary_id)
        )
        return detached

    # ----- branded links (draft settings; distributed in T6) ------------------------------------------

    def links(self, grant: TenantGrant) -> list[BrandedLink]:
        tenant = self._tenant(grant, Permission.VIEW_CONTENT)
        rows = self._all("SELECT * FROM branded_links WHERE tenant_id = ? ORDER BY slug", tenant)
        return [_link(row) for row in rows]

    def _link_row(self, tenant: str, link_id: str) -> sqlite3.Row:
        if not is_id(LINK_ID, link_id):
            raise NotFoundError("link")
        row = self._one("SELECT * FROM branded_links WHERE tenant_id = ? AND link_id = ?", tenant, link_id)
        if row is None:
            raise NotFoundError("link")
        return row

    def save_link(self, grant: TenantGrant, link: BrandedLink, expected_version: int | None) -> BrandedLink:
        tenant = self._tenant(grant, Permission.EDIT_CONTENT, writes=True)
        if link.tenant_id != tenant:
            raise ForbiddenError("tenant")
        if link.itinerary_id is not None:
            try:
                self.itinerary(grant, link.itinerary_id)
            except NotFoundError as exc:
                raise InvalidInputError("itinerary_id", "is not an itinerary of this organisation") from exc
        clash = self._one(
            "SELECT link_id FROM branded_links WHERE tenant_id = ? AND slug = ? AND link_id != ?",
            tenant,
            link.slug,
            link.link_id,
        )
        if clash is not None:
            raise ConflictError(SLUG_TAKEN)
        if expected_version is None:
            count = self._one("SELECT count(*) FROM branded_links WHERE tenant_id = ?", tenant)
            if count is not None and count[0] >= MAX_LINKS:
                raise ConflictError(LIMIT_REACHED)
            self._db.execute(
                "INSERT INTO branded_links (tenant_id, link_id, slug, label, itinerary_id, version, "
                "updated_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (tenant, link.link_id, link.slug, link.label, link.itinerary_id, link.updated_at),
            )
        else:
            self._link_row(tenant, link.link_id)
            changed = self._db.execute(
                "UPDATE branded_links SET slug = ?, label = ?, itinerary_id = ?, version = version + 1, "
                "updated_at = ? WHERE tenant_id = ? AND link_id = ? AND version = ?",
                (
                    link.slug,
                    link.label,
                    link.itinerary_id,
                    link.updated_at,
                    tenant,
                    link.link_id,
                    expected_version,
                ),
            ).rowcount
            if changed != 1:
                raise ConflictError(EDIT_CONFLICT)
        return _link(self._link_row(tenant, link.link_id))

    def delete_link(self, grant: TenantGrant, link_id: str) -> bool:
        """Deletes the link; True when it had a guide (tourism product T6), which goes with it, with its code
        and its figures. Only an administrator deletes a link whose guide was approved: an editor's deletion
        is refused (``guide_exists``, T6 review F3)."""
        tenant = self._tenant(grant, Permission.EDIT_CONTENT, writes=True)
        self._link_row(tenant, link_id)
        guided = self._one("SELECT 1 FROM guides WHERE tenant_id = ? AND link_id = ?", tenant, link_id)
        if guided is not None and not grant.allows(Permission.MANAGE_GUIDES):
            raise ConflictError(GUIDE_EXISTS)
        self._db.execute("DELETE FROM branded_links WHERE tenant_id = ? AND link_id = ?", (tenant, link_id))
        return guided is not None

    # ----- guest guides (tourism product T6) -----------------------------------------------------------

    def _guide_rows(self, tenant: str, link_id: str | None = None) -> list[sqlite3.Row]:
        """Each branded link of the organisation with its approval, if any, and the current versions of the
        link and of the itinerary the approval named; every join stays inside the organisation."""
        return self._all(
            "SELECT l.link_id, l.slug, l.version AS link_version, l.itinerary_id AS link_itinerary, "
            "g.code, g.state, g.link_version AS approved_link_version, g.itinerary_id AS approved_itinerary, "
            "g.itinerary_version AS approved_itinerary_version, g.version, g.approved_by, g.approved_at, "
            "i.version AS itinerary_version "
            "FROM branded_links AS l "
            "LEFT JOIN guides AS g ON g.tenant_id = l.tenant_id AND g.link_id = l.link_id "
            "LEFT JOIN itineraries AS i ON i.tenant_id = l.tenant_id AND i.itinerary_id = g.itinerary_id "
            "WHERE l.tenant_id = ? AND (? IS NULL OR l.link_id = ?) ORDER BY l.slug",
            tenant,
            link_id,
            link_id,
        )

    def guides(self, grant: TenantGrant) -> list[Guide]:
        tenant = self._tenant(grant, Permission.VIEW_CONTENT)
        return [_guide(tenant, row) for row in self._guide_rows(tenant)]

    def guide(self, grant: TenantGrant, link_id: str) -> Guide:
        tenant = self._tenant(grant, Permission.VIEW_CONTENT)
        if not is_id(LINK_ID, link_id):
            raise NotFoundError("link")
        rows = self._guide_rows(tenant, link_id)
        if not rows:
            raise NotFoundError("link")
        return _guide(tenant, rows[0])

    def set_guide(
        self,
        grant: TenantGrant,
        link_id: str,
        status: GuideStatus,
        link_version: int | None,
        itinerary_version: int | None,
        now: str,
    ) -> Guide:
        """An administrator's decision about a link's guide. ``preview`` approves the link and its itinerary
        at the versions the administrator saw (else ``edited_since``); ``disabled`` withdraws an approved
        guide. The code is made at the first approval and never changes."""
        tenant = self._tenant(grant, Permission.MANAGE_GUIDES, writes=True)
        link = self._link_row(tenant, link_id)
        approved = self._one("SELECT 1 FROM guides WHERE tenant_id = ? AND link_id = ?", tenant, link_id)
        if status is GuideStatus.PREVIEW:
            if link_version is None or itinerary_version is None:
                raise InvalidInputError("link_version", "an approval names the link and itinerary versions")
            if link["version"] != link_version:
                raise ConflictError(EDIT_CONFLICT)
            if link["itinerary_id"] is None:
                raise ConflictError(NO_ITINERARY)
            itinerary = self._one(
                "SELECT version FROM itineraries WHERE tenant_id = ? AND itinerary_id = ?",
                tenant,
                link["itinerary_id"],
            )
            if itinerary is None or itinerary["version"] != itinerary_version:
                raise ConflictError(EDIT_CONFLICT)
            if approved is None:
                self._db.execute(
                    "INSERT INTO guides (tenant_id, link_id, code, state, link_version, itinerary_id, "
                    "itinerary_version, version, approved_by, approved_at, updated_at) "
                    "VALUES (?, ?, ?, 'preview', ?, ?, ?, 1, ?, ?, ?)",
                    (
                        tenant,
                        link_id,
                        new_code(),
                        link_version,
                        link["itinerary_id"],
                        itinerary_version,
                        grant.user_id,
                        now,
                        now,
                    ),
                )
            else:
                self._db.execute(
                    "UPDATE guides SET state = 'preview', link_version = ?, itinerary_id = ?, "
                    "itinerary_version = ?, version = version + 1, approved_by = ?, approved_at = ?, "
                    "updated_at = ? WHERE tenant_id = ? AND link_id = ?",
                    (
                        link_version,
                        link["itinerary_id"],
                        itinerary_version,
                        grant.user_id,
                        now,
                        now,
                        tenant,
                        link_id,
                    ),
                )
        elif status is GuideStatus.DISABLED:
            if approved is None:
                raise ConflictError(NOT_APPROVED)
            self._db.execute(
                "UPDATE guides SET state = 'disabled', version = version + 1, updated_at = ? "
                "WHERE tenant_id = ? AND link_id = ?",
                (now, tenant, link_id),
            )
        else:
            raise InvalidInputError("status", "must be preview or disabled")
        return self.guide(grant, link_id)

    def figures(self, grant: TenantGrant, start: str, end: str, today: str, kept_days: int) -> list[Figure]:
        """The organisation's own figures of at least ``SUPPRESS_BELOW`` between two days, after the expired
        figures of every organisation are deleted. Smaller figures never leave the store, and nothing in the
        result tells a figure below the threshold from none at all (a member who also sends events can work
        one out: see ``domain/guest_guides.py``)."""
        tenant = self._tenant(grant, Permission.VIEW_FIGURES, writes=True)
        self._purge_counts(today, kept_days)
        rows = self._all(
            "SELECT day, link_id, event, landmark_id, source, count FROM guest_counts "
            "WHERE tenant_id = ? AND day >= ? AND day <= ? AND day >= ? AND keep_until >= ? AND count >= ? "
            "ORDER BY day, link_id, event, landmark_id, source LIMIT ?",
            tenant,
            start,
            end,
            kept_from(today, kept_days),
            today,
            SUPPRESS_BELOW,
            MAX_FIGURE_ROWS + 1,
        )
        return [_figure(row) for row in rows]

    # ----- audit --------------------------------------------------------------------------------------

    def audit(self, grant: TenantGrant, limit: int, before: int | None = None) -> list[AuditRecord]:
        """The organisation's latest records, or those numbered below ``before`` (paging)."""
        tenant = self._tenant(grant, Permission.VIEW_AUDIT)
        rows = self._all(
            "SELECT * FROM audit_log WHERE tenant_id = ? AND (? IS NULL OR tenant_seq < ?) "
            "ORDER BY tenant_seq DESC LIMIT ?",
            tenant,
            before,
            before,
            max(1, min(limit, 500)),
        )
        return [_audit(row) for row in rows]

    def record(
        self,
        grant: TenantGrant,
        action: Action,
        target: tuple[str, str],
        fields: tuple[str, ...],
        now: str,
        value: str | None = None,
    ) -> None:
        """One audit record of a member's change, in the transaction of the change it describes (both
        commit, or neither), in the grant's own organisation only, for an action the grant's role may take
        (post-fix review N5). An operator's changes and the command line's are audited by their own
        operations."""
        permission = MEMBER_ACTIONS.get(action)
        if permission is None:
            raise ForbiddenError("action")
        tenant = self._tenant(grant, permission, writes=True)
        self._append(tenant, grant.user_id, action, target, fields, now, value)

    def _append(
        self,
        tenant: str,
        actor_user_id: str | None,
        action: Action,
        target: tuple[str, str],
        fields: tuple[str, ...],
        now: str,
        value: str | None,
    ) -> None:
        if value is not None and (value not in AUDIT_VALUES or value not in ACTION_VALUES.get(action, ())):
            raise InvalidInputError("value", "is not a role or a status this action records")
        pattern = _AUDIT_OBJECTS.get(target[0])
        if (
            target[0] != ACTION_OBJECTS.get(action)
            or pattern is None
            or not is_id(pattern, target[1])
            or (target[0] == "organisation" and target[1] != tenant)
            or not set(fields) <= AUDIT_FIELDS
        ):
            raise InvalidInputError("audit", "names an unknown object or field")
        self._db.execute(
            "INSERT INTO audit_log (tenant_id, tenant_seq, at, actor_user_id, action, object_type, "
            "object_id, fields, value) VALUES (?, (SELECT COALESCE(MAX(tenant_seq), 0) + 1 "
            "FROM audit_log WHERE tenant_id = ?), ?, ?, ?, ?, ?, ?, ?)",
            (
                tenant,
                tenant,
                now,
                actor_user_id,
                action.value,
                target[0],
                target[1],
                json.dumps(list(fields)),
                value,
            ),
        )

    # ----- platform operator: organisation metadata only ----------------------------------------------

    def all_organisations(self, grant: OperatorGrant) -> list[Organisation]:
        self._operator(grant)
        rows = self._all("SELECT * FROM organisations ORDER BY display_name, tenant_id")
        return [_organisation(row) for row in rows]

    def _enrollable(self, user_id: str, field_name: str) -> User:
        """An existing, active user that is not an operator account: operators never hold a membership, so
        the platform cannot give itself a tenant's data by enrolment."""
        user = self._user(user_id)
        if user is None or user.status is not Status.ACTIVE:
            raise NotFoundError("user")
        if user.is_operator:
            raise InvalidInputError(field_name, "must not be an operator account")
        return user

    def create_organisation(
        self, grant: OperatorGrant, name: str, admin_user_id: str, now: str
    ) -> Organisation:
        """Creates an organisation with its first administrator, and audits both in its new log."""
        self._operator(grant, writes=True)
        self._enrollable(admin_user_id, "admin_user_id")
        tenant = new_id("org")
        self._db.execute(
            "INSERT INTO organisations (tenant_id, display_name, description, website, status, version, "
            "created_at, updated_at) VALUES (?, ?, '', '', 'active', 1, ?, ?)",
            (tenant, clean_name(name), now, now),
        )
        self._db.execute(
            "INSERT INTO memberships (tenant_id, user_id, role, created_at) VALUES (?, ?, 'admin', ?)",
            (tenant, admin_user_id, now),
        )
        self._append(
            tenant,
            grant.user_id,
            Action.ORGANISATION_CREATED,
            ("organisation", tenant),
            ("display_name",),
            now,
            None,
        )
        self._append(
            tenant,
            grant.user_id,
            Action.MEMBER_ADDED,
            ("member", admin_user_id),
            ("role",),
            now,
            Role.ADMIN.value,
        )
        row = self._one("SELECT * FROM organisations WHERE tenant_id = ?", tenant)
        assert row is not None  # noqa: S101 - inserted just above, in this transaction
        return _organisation(row)

    def enrol(self, grant: OperatorGrant, tenant_id: str, user_id: str, role: Role, now: str) -> Member:
        """The platform adds an existing user to an organisation (the development stand-in for onboarding,
        D-Q42): the organisation's administrators see it in their audit log. The operator learns no member's
        name or role; a refusal does tell whether this user is already a member (409) or the organisation
        is full, which is the platform's own knowledge (post-fix review N3, documented in D-044)."""
        self._operator(grant, writes=True)
        if (
            not is_id(TENANT_ID, tenant_id)
            or self._one("SELECT 1 FROM organisations WHERE tenant_id = ?", tenant_id) is None
        ):
            raise NotFoundError("organisation")
        self._enrollable(user_id, "user_id")
        current = self._members(tenant_id)
        if any(row["user_id"] == user_id for row in current):
            raise ConflictError(ALREADY_MEMBER)
        if len(current) >= MAX_MEMBERS:
            raise ConflictError(LIMIT_REACHED)
        self._db.execute(
            "INSERT INTO memberships (tenant_id, user_id, role, created_at) VALUES (?, ?, ?, ?)",
            (tenant_id, user_id, role.value, now),
        )
        self._append(
            tenant_id, grant.user_id, Action.MEMBER_ADDED, ("member", user_id), ("role",), now, role.value
        )
        row = next(row for row in self._members(tenant_id) if row["user_id"] == user_id)
        return _member(row)

    def set_organisation_status(self, grant: OperatorGrant, tenant_id: str, status: Status, now: str) -> None:
        self._operator(grant, writes=True)
        if not is_id(TENANT_ID, tenant_id):
            raise NotFoundError("organisation")
        changed = self._db.execute(
            "UPDATE organisations SET status = ?, updated_at = ? WHERE tenant_id = ?",
            (status.value, now, tenant_id),
        ).rowcount
        if changed != 1:
            raise NotFoundError("organisation")
        self._append(
            tenant_id,
            grant.user_id,
            Action.ORGANISATION_STATUS,
            ("organisation", tenant_id),
            ("status",),
            now,
            status.value,
        )


class SqliteAdminTransaction(SqliteTransaction):
    """The command line's transaction (``eye-of-ra portal-*``): development users, the synthetic seed and
    account status. No HTTP route is given one; the application's ``PortalStore`` protocol does not name these
    methods (review finding M2)."""

    def user(self, user_id: str) -> User | None:
        return self._user(user_id)

    def add_user(self, display_name: str, *, operator: bool = False, now: str | None = None) -> User:
        self._writable()
        user_id = new_id("usr")
        self._db.execute(
            "INSERT INTO users (user_id, display_name, status, session_version, is_operator, created_at) "
            "VALUES (?, ?, 'active', 1, ?, ?)",
            (user_id, clean_name(display_name), int(operator), now or _utc_now()),
        )
        user = self._user(user_id)
        assert user is not None  # noqa: S101 - inserted just above, in this transaction
        return user

    def has_users(self) -> bool:
        return self._one("SELECT 1 FROM users LIMIT 1") is not None

    def seed_organisation(self, name: str, members: list[tuple[str, Role]], now: str) -> str:
        """A synthetic organisation with its members, for the command-line seed only; its creation and each
        membership are audited as done by the platform's command line (no actor)."""
        self._writable()
        tenant = new_id("org")
        self._db.execute(
            "INSERT INTO organisations (tenant_id, display_name, description, website, status, version, "
            "created_at, updated_at) VALUES (?, ?, '', '', 'active', 1, ?, ?)",
            (tenant, clean_name(name), now, now),
        )
        self._append(
            tenant, None, Action.ORGANISATION_CREATED, ("organisation", tenant), ("display_name",), now, None
        )
        for user_id, role in members:
            self._enrollable(user_id, "user_id")
            self._db.execute(
                "INSERT INTO memberships (tenant_id, user_id, role, created_at) VALUES (?, ?, ?, ?)",
                (tenant, user_id, role.value, now),
            )
            self._append(tenant, None, Action.MEMBER_ADDED, ("member", user_id), ("role",), now, role.value)
        return tenant

    def set_user_status(self, user_id: str, status: Status, now: str | None = None) -> User:
        """Suspends or reactivates a user; either way every token issued before stops working. Audited in
        every organisation the user is a member of, as done by the platform's command line (review finding
        L4): an organisation's administrators see when a member's account changed."""
        self._writable()
        changed = self._db.execute(
            "UPDATE users SET status = ?, session_version = session_version + 1 WHERE user_id = ?",
            (status.value, user_id),
        ).rowcount
        user = self._user(user_id)
        if changed != 1 or user is None:
            raise NotFoundError("user")
        at = now or _utc_now()
        for row in self._all(
            "SELECT tenant_id FROM memberships WHERE user_id = ? ORDER BY tenant_id", user_id
        ):
            self._append(
                row["tenant_id"],
                None,
                Action.MEMBER_ACCOUNT,
                ("member", user_id),
                ("status",),
                at,
                status.value,
            )
        return user

    def guide_stops(self, tenant_id: str, link_id: str) -> tuple[str, ...]:
        """The places of an approved guide's itinerary, for the command line's synthetic figures."""
        if not is_id(TENANT_ID, tenant_id) or not is_id(LINK_ID, link_id):
            raise NotFoundError("guide")
        row = self._one(
            "SELECT i.stops FROM guides AS g JOIN itineraries AS i "
            "ON i.tenant_id = g.tenant_id AND i.itinerary_id = g.itinerary_id "
            "WHERE g.tenant_id = ? AND g.link_id = ?",
            tenant_id,
            link_id,
        )
        if row is None:
            raise NotFoundError("guide")
        return tuple(json.loads(row["stops"]))

    def seed_guest_counts(
        self,
        tenant_id: str,
        link_id: str,
        counts: list[tuple[str, GuestEvent, str | None, int]],
        today: str,
        kept_days: int,
    ) -> int:
        """Synthetic figures for an approved guide (``eye-of-ra portal-seed-guest-counts``): each row's day,
        event, place (one of the approved itinerary's) and number, of origin ``synthetic``. Returns the rows
        written."""
        self._writable()
        row = self._one(
            "SELECT i.stops FROM guides AS g JOIN itineraries AS i "
            "ON i.tenant_id = g.tenant_id AND i.itinerary_id = g.itinerary_id "
            "WHERE g.tenant_id = ? AND g.link_id = ?",
            tenant_id,
            link_id,
        )
        if row is None:
            raise NotFoundError("guide")
        stops = set(json.loads(row["stops"]))
        self._purge_counts(today, kept_days)
        first = kept_from(today, kept_days)
        for day, event, landmark_id, number in counts:
            _check_event(event, landmark_id, stops)
            if not first <= day <= today:
                raise InvalidInputError("day", "must be a kept day, not in the future")
            added = min(number, MAX_DAILY_COUNT)
            self._add_count(
                tenant_id, link_id, day, event, landmark_id, CountSource.SYNTHETIC, added, kept_days
            )
        return len(counts)


class SqliteGuestTransaction(_Transaction):
    """A guest's transaction (``GuestTransaction``, tourism product T6): no identity and no grant. It has no
    tenant method at all; it answers a guide's public view by code and adds one to its figures, and returns
    no identifier of any organisation, link, itinerary or user."""

    def _available(self, code: str) -> sqlite3.Row:
        """The guide of this code, if guests may see it now: in the preview, unchanged since its approval (the
        link, and the itinerary the approval named, at the approved versions), of an active organisation.
        An unknown or malformed code is "not found"; a known one that is not shown is "unavailable"."""
        if not self._open or not is_code(code):
            raise NotFoundError("guide")
        row = self._one(
            "SELECT g.tenant_id, g.link_id, g.state, g.link_version AS approved_link_version, "
            "g.itinerary_id AS approved_itinerary, g.itinerary_version AS approved_itinerary_version, "
            "l.version AS link_version, l.itinerary_id AS link_itinerary, l.label, "
            "i.version AS itinerary_version, i.title, i.note, i.stops, "
            "o.display_name, o.status AS organisation_status "
            "FROM guides AS g "
            "JOIN branded_links AS l ON l.tenant_id = g.tenant_id AND l.link_id = g.link_id "
            "JOIN organisations AS o ON o.tenant_id = g.tenant_id "
            "LEFT JOIN itineraries AS i ON i.tenant_id = g.tenant_id AND i.itinerary_id = g.itinerary_id "
            "WHERE g.code = ?",
            code,
        )
        if row is None:
            raise NotFoundError("guide")
        if (
            row["organisation_status"] != Status.ACTIVE.value
            or row["state"] != GuideStatus.PREVIEW.value
            or row["link_version"] != row["approved_link_version"]
            or row["link_itinerary"] != row["approved_itinerary"]
            or row["itinerary_version"] is None
            or row["itinerary_version"] != row["approved_itinerary_version"]
        ):
            raise GuideUnavailableError("guide")
        return row

    def guest_guide(self, code: str) -> GuestGuide:
        row = self._available(code)
        return GuestGuide(
            partner_name=row["display_name"],
            label=row["label"],
            title=row["title"],
            note=row["note"],
            stops=tuple(json.loads(row["stops"])),
            limit_key=_limit_key(row["tenant_id"]),
        )

    def count(
        self, code: str, event: GuestEvent, landmark_id: str | None, today: str, kept_days: int
    ) -> bool:
        """Adds one to the guide's figure of today, this event and place, of origin ``local_preview``: an
        opening has no place, a place must be one of the guide's. False when the day's figure is already at
        ``MAX_DAILY_COUNT``. Expired figures of every organisation are deleted first."""
        self._writable()
        row = self._available(code)
        _check_event(event, landmark_id, set(json.loads(row["stops"])))
        self._purge_counts(today, kept_days)
        return self._add_count(
            row["tenant_id"],
            row["link_id"],
            today,
            event,
            landmark_id,
            CountSource.LOCAL_PREVIEW,
            1,
            kept_days,
        )

    def purge(self, today: str, kept_days: int) -> int:
        """Deletes the expired figures of every organisation (at the service's start, T6 review F2)."""
        return self._purge_counts(today, kept_days)


_LIMIT_KEY_SECRET: Final = secrets.token_bytes(32)
"""Drawn anew in every process and never written anywhere: the key of ``_limit_key``."""


def _limit_key(tenant_id: str) -> str:
    """An opaque key of an organisation for the in-memory limit of all its guides' events (T6 final review
    F2): a keyed hash with a key of this process only, so that it is no identifier outside this process."""
    return hmac.new(_LIMIT_KEY_SECRET, tenant_id.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def _check_event(event: GuestEvent, landmark_id: str | None, stops: set[str]) -> None:
    if event is GuestEvent.OPENED:
        if landmark_id is not None:
            raise InvalidInputError("landmark_id", "an opening names no place")
    elif event is GuestEvent.LANDMARK_VIEWED:
        if landmark_id not in stops:
            raise InvalidInputError("landmark_id", "is not a place of this guide")
    else:
        raise InvalidInputError("event", "must be opened or landmark_viewed")


def _guide(tenant: str, row: sqlite3.Row) -> Guide:
    if row["state"] is None:
        status = GuideStatus.DRAFT
    elif row["state"] == GuideStatus.DISABLED.value:
        status = GuideStatus.DISABLED
    elif (
        row["link_version"] == row["approved_link_version"]
        and row["link_itinerary"] == row["approved_itinerary"]
        and row["itinerary_version"] is not None
        and row["itinerary_version"] == row["approved_itinerary_version"]
    ):
        status = GuideStatus.PREVIEW
    else:
        status = GuideStatus.CHANGED
    return Guide(
        tenant_id=tenant,
        link_id=row["link_id"],
        status=status,
        code=row["code"],
        approved_at=row["approved_at"],
        approved_by=row["approved_by"],
        approved_link_version=row["approved_link_version"],
        approved_itinerary_version=row["approved_itinerary_version"],
        version=row["version"] or 0,
    )


def _figure(row: sqlite3.Row) -> Figure:
    return Figure(
        day=row["day"],
        link_id=row["link_id"],
        event=GuestEvent(row["event"]),
        landmark_id=row["landmark_id"] or None,
        source=CountSource(row["source"]),
        count=row["count"],
    )


_AUDIT_OBJECTS: Final = {
    "organisation": TENANT_ID,
    "member": USER_ID,
    "itinerary": ITINERARY_ID,
    "link": LINK_ID,
}


def _fields_of(grant: TenantGrant | OperatorGrant) -> tuple[object, ...]:
    if isinstance(grant, TenantGrant):
        return (grant.tenant_id, grant.user_id, grant.role)
    return (grant.user_id,)


def _user(row: sqlite3.Row) -> User:
    return User(
        user_id=row["user_id"],
        display_name=row["display_name"],
        status=Status(row["status"]),
        session_version=row["session_version"],
        is_operator=bool(row["is_operator"]),
    )


def _organisation(row: sqlite3.Row) -> Organisation:
    return Organisation(
        tenant_id=row["tenant_id"],
        display_name=row["display_name"],
        description=row["description"],
        website=row["website"],
        status=Status(row["status"]),
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _member(row: sqlite3.Row) -> Member:
    return Member(
        tenant_id=row["tenant_id"],
        user_id=row["user_id"],
        display_name=row["display_name"],
        role=Role(row["role"]),
        created_at=row["created_at"],
        active=row["user_status"] == Status.ACTIVE.value,
    )


def _itinerary(row: sqlite3.Row) -> Itinerary:
    return Itinerary(
        tenant_id=row["tenant_id"],
        itinerary_id=row["itinerary_id"],
        title=row["title"],
        note=row["note"],
        stops=tuple(json.loads(row["stops"])),
        version=row["version"],
        updated_at=row["updated_at"],
        updated_by=row["updated_by"],
    )


def _link(row: sqlite3.Row) -> BrandedLink:
    return BrandedLink(
        tenant_id=row["tenant_id"],
        link_id=row["link_id"],
        slug=row["slug"],
        label=row["label"],
        itinerary_id=row["itinerary_id"],
        version=row["version"],
        updated_at=row["updated_at"],
    )


def _audit(row: sqlite3.Row) -> AuditRecord:
    """The organisation's own record number is shown; the global ``seq`` never leaves the store."""
    return AuditRecord(
        seq=row["tenant_seq"],
        tenant_id=row["tenant_id"],
        at=row["at"],
        actor_user_id=row["actor_user_id"],
        action=row["action"],
        object_type=row["object_type"],
        object_id=row["object_id"],
        fields=tuple(json.loads(row["fields"])),
        value=row["value"],
    )
