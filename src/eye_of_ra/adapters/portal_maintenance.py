"""Backup, restore and integrity checks of the partner portal's SQLite store (tourism product T7, D-046
Proposed; D-Q42 and D-Q44 OPEN).

Restricted engineering on synthetic stores only. What this gives an operator, and what it does not:

- **A consistent backup** (``backup_store``): SQLite's online backup copies one transaction-consistent
  snapshot into memory, also while the service writes, and the snapshot is checked there. Its image (one
  file, rollback journal) is written once into a file created exclusively with owner-only permissions where
  the file system has them, read back, and linked into place only if nothing exists there: an existing file is
  never replaced, even one that appears meanwhile. The SHA-256 the command prints is that of the image made in
  memory. A manifest beside it records the SHA-256, size, schema version and the number of rows per table
  (numbers only, no content).
- **A verified restore** (``restore_store``): the backup's bytes are read once, and those bytes are what is
  checked: their SHA-256 against the manifest and against the value the backup command printed, which the
  operator kept apart from the backup and must give (a backup and its manifest can be changed together:
  T7 final review FR-A1). In memory, the exact schema is checked, every user's session is ended, and every
  check below runs. The image is written once, marked as incomplete (a schema version no program of this
  service accepts)
  until its last four-byte write, and linked into place only if the target and its side files still do not
  exist. A failure leaves no partial file behind.
- **No SQLite connection opens a partial file** (final review FR-C1 to FR-C3): a side file planted beside one
  is never read into a backup or a restored store, and no transaction on disk can be torn.
- **An integrity check** (``verify_store``): SQLite's ``integrity_check`` and ``foreign_key_check``, the exact
  schema of this version (no trigger, table, index or view added, changed or dropped), the audit log (numbered
  without a gap or a repeat in every organisation, each organisation with its records, no record missing
  after the last), no operator holding a membership, every guide's code of its form and its itinerary not of
  another organisation, and no session version beyond the range a restore can move safely. Notes (not
  problems) report states the application produces, such as a guide whose itinerary was deleted, which shows
  guests nothing.

**What it is not.** Not encryption: a backup holds everything the store holds, in clear (deployment-specific
encryption at rest and of backups is a decision with D-Q44). Not authority: a process that can write the file
can change who holds which role consistently, and these checks find damage and many kinds of tampering, not
all (THREAT_MODEL.md T9, T16; the SQLite trust boundary of D-044 item 12 stays). The hash kept apart is an
integrity reference, only as trustworthy as the place it is kept; nothing here authenticates who made a
backup (no signature: a production requirement with D-Q44). A
restore brings back the store as it was: every change made after the backup (a member removed, a user
suspended, a guide withdrawn) must be made again. Not proof of production recovery: a local drill on a
synthetic store shows the procedure works on this machine only.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from eye_of_ra.adapters.portal_store import (
    BUSY_TIMEOUT_MS,
    SCHEMA_VERSION,
    PortalStoreError,
    schema_problem,
)
from eye_of_ra.domain.guest_guides import CODE

BACKUP_FORMAT: Final = 1
MANIFEST_SUFFIX: Final = ".manifest.json"
SIDE_FILES: Final = ("-wal", "-shm", "-journal")
"""Files SQLite keeps beside a database: a stale or planted one would be read into it (T7 review B-F6)."""
TABLES: Final = (
    "users",
    "organisations",
    "memberships",
    "itineraries",
    "branded_links",
    "audit_log",
    "guides",
    "guest_counts",
)
_CHUNK: Final = 1 << 20
_PRIVATE: Final = 0o600
SESSION_SHIFT_RANGE: Final = (1 << 32, 1 << 48)
"""A restore moves every session version by one random offset in this range, drawn anew for each restore.
No version the live store reached after the backup can equal one it gives (fewer than 2^32 changes); one
that another restore gave can, with a probability of at most (k_a + k_b + 1) / (2^48 - 2^32) for k status
changes after each (T7 post-fix review R-1; THREAT_MODEL.md T21). A new development secret voids every earlier
token with certainty."""
SESSION_VERSION_LIMIT: Final = 1 << 62
"""The highest session version a store may hold: a restore adds less than 2^48 and SQLite's integers end at
2^63 - 1, so a version above this is a problem, and a restore that would pass it is refused (final review
FR-A3)."""
INCOMPLETE_VERSION: Final = 0x52535452
"""The schema version a restored copy carries until its last write: never a version of the portal's schema,
so the service, ``portal-init`` and ``portal-verify`` refuse a copy an interrupted restore left (final review
FR-A2)."""
_HEADER_BYTES: Final = 100
_SQLITE_MAGIC: Final = b"SQLite format 3\x00"
_USER_VERSION_AT: Final = slice(60, 64)
_FORMAT_VERSIONS_AT: Final = slice(18, 20)
_ROLLBACK: Final = b"\x01\x01"
_WAL: Final = b"\x02\x02"
_REFERENCE: Final = re.compile(r"[0-9a-f]{64}")


class MaintenanceError(PortalStoreError):
    """A backup, restore or check that cannot be done safely: nothing was written in its place."""


@dataclass(frozen=True, slots=True)
class StoreReport:
    """What a check found: no problem means the store passed every check. Notes describe states the
    application itself produces and are not problems."""

    problems: tuple[str, ...]
    schema_version: int
    rows: dict[str, int]
    notes: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.problems


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_path(backup: Path) -> Path:
    return backup.with_name(backup.name + MANIFEST_SUFFIX)


def _beside(path: Path) -> list[Path]:
    return [path, *(path.with_name(path.name + suffix) for suffix in SIDE_FILES)]


def _connect_read_only(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise MaintenanceError("the file does not exist")
    uri = f"{path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    connection.execute("PRAGMA trusted_schema = OFF")
    connection.execute("PRAGMA query_only = ON")
    return connection


def _rows(connection: sqlite3.Connection) -> dict[str, int]:
    return {
        table: int(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608 - constants
        for table in TABLES
    }


def _audit_problems(connection: sqlite3.Connection) -> list[str]:
    """The audit log is append-only: in every organisation its records are numbered 1, 2, … n, every
    organisation has the records of its creation, and the global numbering has no record missing, at the end
    included (SQLite's own counter of the table remembers the last number given)."""
    problems: list[str] = []
    per_tenant = connection.execute(
        "SELECT tenant_id, count(*), min(tenant_seq), max(tenant_seq), count(DISTINCT tenant_seq) "
        "FROM audit_log GROUP BY tenant_id"
    ).fetchall()
    gaps = sum(1 for _tenant, n, low, high, distinct in per_tenant if (low, high, distinct) != (1, n, n))
    if gaps:
        problems.append(f"audit log: {gaps} organisation(s) with records missing or repeated")
    silent = connection.execute(
        "SELECT count(*) FROM organisations AS o WHERE NOT EXISTS "
        "(SELECT 1 FROM audit_log AS a WHERE a.tenant_id = o.tenant_id)"
    ).fetchone()[0]
    if silent:
        problems.append(f"audit log: {silent} organisation(s) without any record")
    count, highest = connection.execute("SELECT count(*), coalesce(max(seq), 0) FROM audit_log").fetchone()
    given = connection.execute(
        "SELECT seq, typeof(seq) FROM sqlite_sequence WHERE name = 'audit_log'"
    ).fetchone()
    if given is not None and given[1] != "integer":
        problems.append("audit log: SQLite's counter of the table is not a number")
    elif count != highest or (given is not None and int(given[0]) != highest):
        problems.append(
            "audit log: records are missing (the numbering has a gap or the last records are gone)"
        )
    return problems


def check_connection(connection: sqlite3.Connection) -> StoreReport:
    """Every check of ``verify_store`` on an open connection (read only)."""
    problems: list[str] = []
    notes: list[str] = []
    version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if version != SCHEMA_VERSION:
        return StoreReport((f"schema version {version}, not {SCHEMA_VERSION}",), version, {})
    reason = schema_problem(connection)
    if reason is not None:
        return StoreReport((reason,), version, {})
    integrity = [row[0] for row in connection.execute("PRAGMA integrity_check").fetchall()]
    if integrity != ["ok"]:
        return StoreReport((f"integrity check: {len(integrity)} problem(s)",), version, {})
    broken = connection.execute("PRAGMA foreign_key_check").fetchall()
    if broken:
        problems.append(f"foreign keys: {len(broken)} broken reference(s)")
    problems.extend(_audit_problems(connection))
    operators = connection.execute(
        "SELECT count(*) FROM memberships AS m JOIN users AS u USING (user_id) WHERE u.is_operator = 1"
    ).fetchone()[0]
    if operators:
        problems.append(
            f"memberships: {operators} held by an operator account (never enrolled by the service)"
        )
    bad_codes = sum(
        1 for (code,) in connection.execute("SELECT code FROM guides") if CODE.fullmatch(str(code)) is None
    )
    if bad_codes:
        problems.append(f"guides: {bad_codes} code(s) not of the guide code's form")
    foreign = connection.execute(
        "SELECT count(*) FROM guides AS g JOIN itineraries AS i ON i.itinerary_id = g.itinerary_id "
        "WHERE i.tenant_id != g.tenant_id"
    ).fetchone()[0]
    if foreign:
        problems.append(f"guides: {foreign} approved for another organisation's itinerary")
    beyond = connection.execute(
        "SELECT count(*) FROM users WHERE session_version > ?", (SESSION_VERSION_LIMIT,)
    ).fetchone()[0]
    if beyond:
        problems.append(f"users: {beyond} session version(s) beyond the range a restore can move safely")
    orphans = connection.execute(
        "SELECT count(*) FROM guides AS g WHERE NOT EXISTS "
        "(SELECT 1 FROM itineraries AS i WHERE i.itinerary_id = g.itinerary_id)"
    ).fetchone()[0]
    if orphans:
        # what an editor's deletion of an approved guide's itinerary leaves (the guide then shows guests
        # nothing): the application's own state, not damage (T7 review B-F1)
        notes.append(f"guides: {orphans} approved for an itinerary since deleted (shown to nobody)")
    return StoreReport(tuple(problems), version, _rows(connection), tuple(notes))


def verify_store(path: Path) -> StoreReport:
    """Checks a store or a backup file without changing its content (beside a store in write-ahead-log mode,
    SQLite may create empty side files, which its next write removes: final review FR-A7)."""
    try:
        connection = _connect_read_only(path)
    except sqlite3.Error as exc:
        raise MaintenanceError(f"the file cannot be opened ({type(exc).__name__})") from exc
    try:
        return check_connection(connection)
    except sqlite3.DatabaseError as exc:
        return StoreReport((f"the file cannot be read ({type(exc).__name__})",), 0, {})
    finally:
        connection.close()


def _refuse_existing(path: Path) -> None:
    for candidate in _beside(path):
        if candidate.exists():
            raise MaintenanceError(f"{candidate.name} already exists; nothing is overwritten")


def _refuse_leftover(path: Path, what: str) -> None:
    """A partial file that an interrupted backup or restore left (the process was stopped before it could
    remove it): named, and never used (final review FR-A2)."""
    for candidate in _beside(path):
        if candidate.exists():
            raise MaintenanceError(
                f"{candidate.name} is left from an interrupted {what}: delete it (it is never to be used), "
                "then try again"
            )


def _create_exclusively(path: Path) -> None:
    """An empty file that did not exist, readable by its owner only where the file system has POSIX
    permissions (on Windows the folder's access control list decides: DEPLOYMENT.md §6)."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        descriptor = os.open(path, flags, _PRIVATE)
    except FileExistsError as exc:
        raise MaintenanceError(f"{path.name} already exists; nothing is overwritten") from exc
    os.close(descriptor)


def _remove(path: Path) -> None:
    for candidate in _beside(path):
        with contextlib.suppress(OSError):
            candidate.unlink(missing_ok=True)


def _write_new(path: Path, data: bytes) -> None:
    """Writes ``data`` to a file that did not exist, readable by its owner only where the file system has
    POSIX permissions."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), _PRIVATE)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(data)


def _place(partial: Path, final: Path) -> None:
    """Links the finished file into place, which fails if anything exists there (no check-then-act window),
    then removes the partial name (T7 review B-F4). A side file that appeared beside the final name since the
    first checks would be read into it: refused (final review FR-A5; a process that can write the folder can
    still race this, which is why the folder is the operator's and the service's only)."""
    for side in _beside(final)[1:]:
        if side.exists():
            raise MaintenanceError(f"{side.name} appeared meanwhile; nothing is placed")
    try:
        os.link(partial, final)
    except FileExistsError as exc:
        raise MaintenanceError(f"{final.name} appeared meanwhile; nothing is overwritten") from exc
    # the file is in place: a partial name that cannot be removed is a leftover, not a failure (review R-3)
    with contextlib.suppress(OSError):
        partial.unlink()


def _image(data: bytes, journal: bytes, user_version: int | None = None) -> bytes:
    """``data`` with its header's file-format bytes set to ``journal`` (rollback or write-ahead log) and, if
    given, its schema version set to ``user_version``."""
    image = bytearray(data)
    image[_FORMAT_VERSIONS_AT] = journal
    if user_version is not None:
        image[_USER_VERSION_AT] = user_version.to_bytes(4, "big")
    return bytes(image)


def _in_memory() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    connection.execute("PRAGMA trusted_schema = OFF")
    return connection


def _snapshot(store: Path) -> tuple[StoreReport, bytes]:
    """SQLite's online backup of ``store`` into memory, checked there. Returns the report and the image of
    one self-contained file (rollback journal). The partial file is written from this image and never opened
    by SQLite, so a side file planted beside it is never read into the backup (final review FR-C1)."""
    reader = _connect_read_only(store)
    try:
        memory = _in_memory()
        try:
            reader.backup(memory)
            report = check_connection(memory)
            image = memory.serialize()
        finally:
            memory.close()
    finally:
        reader.close()
    return report, _image(image, _ROLLBACK)


def _write_image(partial: Path, image: bytes) -> None:
    """Writes ``image`` once into the empty file ``partial``, makes it durable, and reads it back: the file
    holds exactly these bytes."""
    with partial.open("r+b") as stream:
        stream.write(image)
        stream.flush()
        os.fsync(stream.fileno())
    if sha256_of(partial) != hashlib.sha256(image).hexdigest():
        raise MaintenanceError("the copy was not written as it was made")


def _set_user_version(partial: Path, version: int) -> None:
    """The last write of a restore: four bytes of the header, made durable."""
    with partial.open("r+b") as stream:
        stream.seek(_USER_VERSION_AT.start)
        stream.write(version.to_bytes(4, "big"))
        stream.flush()
        os.fsync(stream.fileno())


def _guarded[T](partial: Path, work: Callable[[], T]) -> T:
    """Runs ``work``; on any failure the partial file and its side files are removed, so that nothing is
    left behind and a retry is not refused (T7 review B-F8)."""
    try:
        return work()
    except BaseException as exc:
        _remove(partial)
        if isinstance(exc, MaintenanceError):
            raise
        # a value that cannot be decoded (a schema in invalid UTF-8) is a refusal too (final recheck FR-D3)
        if isinstance(exc, (sqlite3.Error, OSError, ValueError)):
            raise MaintenanceError(f"the operation failed ({type(exc).__name__}); nothing was kept") from exc
        raise


def backup_store(store: Path, backup: Path, now: str | None = None) -> dict[str, Any]:
    """Writes a verified backup of ``store`` to ``backup`` and its manifest beside it; returns the
    manifest. A store that fails its checks is not backed up (copy its files with the service stopped to keep
    them as evidence: DEPLOYMENT.md §7)."""
    _refuse_existing(backup)
    target = manifest_path(backup)
    if target.exists():
        raise MaintenanceError("the manifest already exists; nothing is overwritten")
    partial = backup.with_name(backup.name + ".partial")
    pending = target.with_name(target.name + ".partial")
    _refuse_leftover(partial, "backup")
    _refuse_leftover(pending, "backup")
    report = verify_store(store)
    if not report.ok:
        raise MaintenanceError(
            "the store fails its checks; no backup was made: " + "; ".join(report.problems)
        )
    backup.parent.mkdir(parents=True, exist_ok=True)
    _create_exclusively(partial)

    def work() -> tuple[StoreReport, str, int]:
        copied, image = _snapshot(store)
        if not copied.ok:
            raise MaintenanceError("the copy failed its checks: " + "; ".join(copied.problems))
        _write_image(partial, image)
        # the hash the command prints is of the bytes made in memory, not of whatever the folder holds
        return copied, hashlib.sha256(image).hexdigest(), len(image)

    copied, digest, size = _guarded(partial, work)
    manifest = {
        "format": BACKUP_FORMAT,
        "kind": "eye-of-ra portal store backup (synthetic development data only)",
        "created_at": now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "schema_version": copied.schema_version,
        "sha256": digest,
        "bytes": size,
        "rows": copied.rows,
        "sqlite_version": sqlite3.sqlite_version,
        "encrypted": False,
    }
    _guarded(partial, lambda: _place(partial, backup))
    written: os.stat_result | None = None
    try:
        # written under a partial name and linked into place: never a truncated manifest under its own name
        # (final review FR-A4)
        _write_new(pending, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
        written = pending.stat()
        _place(pending, target)
    except BaseException as exc:
        # a backup without its manifest cannot be restored: neither is kept, whatever stopped the writing,
        # also after the link (review R-3; final review FR-A4, FR-C4)
        with contextlib.suppress(OSError):
            if written is not None and os.path.samestat(target.stat(), written):
                target.unlink()
        for leftover in (pending, backup):
            with contextlib.suppress(OSError):
                leftover.unlink(missing_ok=True)
        if isinstance(exc, (OSError, MaintenanceError)):
            raise MaintenanceError(
                f"the manifest could not be written ({type(exc).__name__}); nothing was kept"
            ) from exc
        raise
    return manifest


def read_manifest(backup: Path) -> dict[str, Any]:
    path = manifest_path(backup)
    if not path.is_file():
        raise MaintenanceError("the backup has no manifest beside it")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MaintenanceError(f"the manifest cannot be read ({type(exc).__name__})") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != BACKUP_FORMAT:
        raise MaintenanceError("the manifest is not of a known format")
    return manifest


@dataclass(frozen=True, slots=True)
class Restored:
    report: StoreReport
    sessions_ended: int


def _restored_image(data: bytes, rows: object) -> tuple[StoreReport, int, bytes]:
    """The backup's bytes loaded into memory and restored there: the exact schema checked first (no trigger
    runs before), every user's session ended in one transaction, then every check of ``verify_store`` and the
    rows against the manifest's. Returns the report, the number of users, and the image of the restored store
    in write-ahead-log mode, as ``portal-init`` makes it. Nothing on disk is opened by SQLite (final review
    FR-C2, FR-C3)."""
    if len(data) < _HEADER_BYTES or not data.startswith(_SQLITE_MAGIC):
        raise MaintenanceError("the backup is not an SQLite database")
    memory = _in_memory()
    try:
        memory.deserialize(_image(data, _ROLLBACK))
        reason = schema_problem(memory)
        if reason is not None:
            raise MaintenanceError("the backup fails its checks: " + reason)
        shift = secrets.randbelow(SESSION_SHIFT_RANGE[1] - SESSION_SHIFT_RANGE[0]) + SESSION_SHIFT_RANGE[0]
        memory.execute("BEGIN IMMEDIATE")
        ended = memory.execute("UPDATE users SET session_version = session_version + ?", (shift,)).rowcount
        memory.execute("COMMIT")
        # every check after the sessions moved: a version beyond the safe range is refused here (FR-A3)
        report = check_connection(memory)
        image = memory.serialize()
    finally:
        memory.close()
    if not report.ok:
        raise MaintenanceError("the backup fails its checks: " + "; ".join(report.problems))
    if report.rows != rows:
        raise MaintenanceError("the backup's rows differ from its manifest")
    return report, int(ended), _image(image, _WAL)


def restore_store(backup: Path, target: Path, expected_sha256: str) -> Restored:
    """Restores ``backup`` to a new store at ``target``. ``expected_sha256`` is the SHA-256 the backup
    command printed, kept apart from the backup: required, since a process that can write a backup can also
    rewrite its manifest (final review FR-A1).

    The backup's bytes are read once, and those bytes are what is checked: their SHA-256 against the manifest
    and against ``expected_sha256``, then, in memory, the exact schema, every user's session ended (every
    session version moved by one random offset: no token issued before the restore matches, with the
    probability THREAT_MODEL.md T21 states), every check and the rows. The image is written once into a new
    file, marked as incomplete (a schema version no program of this service accepts), made durable and read
    back; the last
    write gives it its schema version. It is linked into place only if the target and its side files still do
    not exist. No SQLite connection opens a file on disk, so no side file is ever read into the store, and a
    copy left by an interrupted restore is either no store or a complete one whose earlier sessions are void.
    Nothing is left behind on a failure."""
    reference = expected_sha256.strip().lower()
    if _REFERENCE.fullmatch(reference) is None:
        raise MaintenanceError(
            "the SHA-256 kept apart from the backup must be the 64 hexadecimal digits portal-backup printed"
        )
    _refuse_existing(target)
    manifest = read_manifest(backup)
    partial = target.with_name(target.name + ".restoring")
    _refuse_leftover(partial, "restore")
    target.parent.mkdir(parents=True, exist_ok=True)
    _create_exclusively(partial)

    def restore() -> Restored:
        data = backup.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != manifest.get("sha256"):
            raise MaintenanceError("the backup does not match its manifest's SHA-256")
        if digest != reference:
            raise MaintenanceError("the backup does not match the SHA-256 kept apart from it")
        report, ended, image = _restored_image(data, manifest.get("rows"))
        # written marked as incomplete and made durable; the last four-byte write gives the schema version:
        # a copy left before it is no store any program accepts (FR-A2), and after it every session is new
        _write_image(partial, _image(image, _WAL, INCOMPLETE_VERSION))
        _set_user_version(partial, SCHEMA_VERSION)
        if sha256_of(partial) != hashlib.sha256(image).hexdigest():
            raise MaintenanceError("the restored copy was not written as it was made")
        return Restored(report, ended)

    restored = _guarded(partial, restore)
    _guarded(partial, lambda: _place(partial, target))
    return restored
