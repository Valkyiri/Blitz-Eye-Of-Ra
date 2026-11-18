"""Partner portal commands (tourism product T5, D-044): development and synthetic data only.

- ``portal-init`` creates the portal's SQLite store at ``EYE_OF_RA_PORTAL_STORE_PATH`` (or checks one);
- ``portal-seed-synthetic`` fills an empty store with fictional organisations and users, labelled as such;
- ``portal-add-user`` adds one fictional development user (no e-mail, no password, no invitation);
- ``portal-user-status`` suspends or reactivates a user, which voids every token issued to them before;
- ``portal-dev-token`` prints a development token for a user. It is the only way to obtain one: no HTTP route
  issues tokens. It needs ``EYE_OF_RA_PORTAL_IDENTITY=fake`` and the secret, on this machine;
- ``portal-seed-guest-counts`` writes SYNTHETIC figures for an approved guest guide (tourism product T6), of
  origin ``synthetic``, so that the partner page's figures can be tried without any visitor;
- ``portal-backup``, ``portal-restore`` and ``portal-verify`` (tourism product T7, D-046): a verified backup
  with a manifest, a restore into a new file only and only with the SHA-256 kept apart from the backup
  (final review FR-A1), and the store's integrity checks
  (``adapters/portal_maintenance.py``). They need only ``EYE_OF_RA_PORTAL_STORE_PATH``.

None of this is production identity (D-Q34 and D-Q42 stay OPEN), and no figure describes tourists (D-Q45).
"""

from __future__ import annotations

import argparse
import random
import sqlite3
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Final

from eye_of_ra.adapters.portal_maintenance import (
    MaintenanceError,
    StoreReport,
    backup_store,
    restore_store,
    verify_store,
)
from eye_of_ra.adapters.portal_store import SCHEMA_VERSION, PortalStoreError, SqlitePortalStore
from eye_of_ra.config.settings import IGNORED_BINARY_DIRS, REPOSITORY_ROOT, Settings
from eye_of_ra.domain.dev_tokens import issue
from eye_of_ra.domain.guest_guides import REPORT_MAX_DAYS, GuestEvent
from eye_of_ra.domain.tenancy import (
    LINK_ID,
    TENANT_ID,
    USER_ID,
    NotFoundError,
    PortalError,
    Role,
    Status,
    is_id,
)

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_USAGE: Final = 2
SYNTHETIC_ORGANISATIONS: Final = (
    (
        "Synthetic Tours Alpha (fictional)",
        (
            ("Synthetic admin A", Role.ADMIN),
            ("Synthetic editor A", Role.EDITOR),
            ("Synthetic viewer A", Role.VIEWER),
        ),
    ),
    ("Synthetic Travel Beta (fictional)", (("Synthetic admin B", Role.ADMIN),)),
)
SYNTHETIC_OPERATOR: Final = "Synthetic platform operator"


def register(commands: Any, settings: Settings) -> None:
    init = commands.add_parser("portal-init", help="create (or check) the partner portal's development store")
    init.set_defaults(handler=cmd_portal_init)
    seed = commands.add_parser(
        "portal-seed-synthetic", help="fill an empty portal store with fictional organisations and users"
    )
    seed.set_defaults(handler=cmd_portal_seed)
    add = commands.add_parser(
        "portal-add-user", help="add one fictional development user to the portal store"
    )
    add.add_argument("--name", required=True, help="a display name (fictional)")
    add.add_argument("--operator", action="store_true", help="make the user a platform operator")
    add.set_defaults(handler=cmd_portal_add_user)
    user_status = commands.add_parser(
        "portal-user-status", help="suspend or reactivate a development user (voids the user's tokens)"
    )
    user_status.add_argument("--user", required=True, help="the user id (usr_...)")
    user_status.add_argument("--status", required=True, choices=[s.value for s in Status])
    user_status.set_defaults(handler=cmd_portal_user_status)
    token = commands.add_parser(
        "portal-dev-token", help="print a development token for a user (development identity only)"
    )
    token.add_argument("--user", required=True, help="the user id (usr_...)")
    token.add_argument("--minutes", type=int, default=30, help="lifetime in minutes (at most the setting)")
    token.set_defaults(handler=cmd_portal_dev_token)
    counts = commands.add_parser(
        "portal-seed-guest-counts",
        help="write SYNTHETIC guest figures for an approved guide (development only; not tourists)",
    )
    counts.add_argument("--tenant", required=True, help="the organisation id (org_...)")
    counts.add_argument("--link", required=True, help="the branded link of the guide (lnk_...)")
    counts.add_argument("--days", type=int, default=14, help="how many days back from today, 1 to 92")
    counts.add_argument("--seed", type=int, default=0, help="the seed of the synthetic numbers")
    counts.set_defaults(handler=cmd_portal_seed_guest_counts)
    backup = commands.add_parser(
        "portal-backup",
        help="write a verified backup of the portal store and its manifest (never overwrites)",
    )
    backup.add_argument("--out", type=Path, required=True, help="the new backup file")
    backup.set_defaults(handler=cmd_portal_backup)
    restore = commands.add_parser(
        "portal-restore",
        help="restore a verified backup to EYE_OF_RA_PORTAL_STORE_PATH, which must not exist",
    )
    restore.add_argument("--from", dest="source", type=Path, required=True, help="the backup file")
    restore.add_argument(
        "--sha256",
        required=True,
        help="the SHA-256 portal-backup printed, kept apart from the backup (required: a backup and its "
        "manifest can be changed together)",
    )
    restore.set_defaults(handler=cmd_portal_restore)
    verify = commands.add_parser("portal-verify", help="check the portal store (or a backup) without writing")
    verify.add_argument("--file", type=Path, default=None, help="a backup to check instead of the store")
    verify.set_defaults(handler=cmd_portal_verify)


def _store(settings: Settings) -> SqlitePortalStore | None:
    if settings.portal_identity != "fake" or settings.portal_store_path is None:
        print(
            "error: the partner portal is off; set EYE_OF_RA_PORTAL_IDENTITY=fake, "
            "EYE_OF_RA_PORTAL_DEV_SECRET "
            "and EYE_OF_RA_PORTAL_STORE_PATH",
            file=sys.stderr,
        )
        return None
    return SqlitePortalStore(settings.portal_store_path)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def cmd_portal_init(_args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    if store is None:
        return EXIT_USAGE
    try:
        store.initialise()
    except PortalStoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    print(f"portal store ready (schema version {SCHEMA_VERSION}); development data only")
    return EXIT_OK


def cmd_portal_seed(_args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    if store is None:
        return EXIT_USAGE
    try:
        store.check()
        with store.admin_transaction() as tx:
            if tx.has_users():
                print(
                    "error: the store is not empty; the synthetic seed only fills an empty store",
                    file=sys.stderr,
                )
                return EXIT_FAILED
            now = _now()
            operator = tx.add_user(SYNTHETIC_OPERATOR, operator=True, now=now)
            print(f"{operator.user_id}  {operator.display_name}  platform operator")
            for name, people in SYNTHETIC_ORGANISATIONS:
                users = [(tx.add_user(person, now=now), role) for person, role in people]
                members = [(user.user_id, role) for user, role in users]
                tenant = tx.seed_organisation(name, members, now)
                print(f"{tenant}  {name}")
                for user, role in users:
                    print(f"  {user.user_id}  {user.display_name}  {role.value}")
    except (PortalStoreError, PortalError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    print("synthetic organisations and users created (fictional; development only)")
    return EXIT_OK


def cmd_portal_add_user(args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    if store is None:
        return EXIT_USAGE
    try:
        store.check()
        with store.admin_transaction() as tx:
            user = tx.add_user(args.name, operator=args.operator, now=_now())
    except (PortalStoreError, PortalError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    print(f"{user.user_id}  {user.display_name}{'  platform operator' if user.is_operator else ''}")
    return EXIT_OK


def cmd_portal_user_status(args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    if store is None:
        return EXIT_USAGE
    try:
        store.check()
        with store.admin_transaction() as tx:
            user = tx.set_user_status(args.user, Status(args.status), _now())
    except (PortalStoreError, PortalError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    print(
        f"{user.user_id}  {user.status.value}; tokens issued before are void (session {user.session_version})"
    )
    return EXIT_OK


def cmd_portal_dev_token(args: argparse.Namespace, settings: Settings) -> int:
    store = _store(settings)
    if store is None or settings.portal_dev_secret is None:
        return EXIT_USAGE
    if not is_id(USER_ID, args.user) or not 1 <= args.minutes <= settings.portal_token_max_minutes:
        print(
            f"error: --user must be a user id and --minutes 1 to {settings.portal_token_max_minutes}",
            file=sys.stderr,
        )
        return EXIT_USAGE
    try:
        store.check()
        with store.admin_transaction(write=False) as tx:
            user = tx.user(args.user)
            if user is None or user.status is not Status.ACTIVE:
                raise NotFoundError("user")
    except (PortalStoreError, PortalError):
        print("error: no active user with this id", file=sys.stderr)
        return EXIT_FAILED
    secret = settings.portal_dev_secret.get_secret_value().encode("utf-8")
    print(issue(secret, user.user_id, user.session_version, now=int(time.time()), minutes=args.minutes))
    return EXIT_OK


def cmd_portal_seed_guest_counts(args: argparse.Namespace, settings: Settings) -> int:
    """Synthetic figures for each of the last ``--days`` days: openings, and openings of each of the guide's
    places, drawn from a seeded generator. Origin ``synthetic``: they describe no visitor."""
    store = _store(settings)
    if store is None:
        return EXIT_USAGE
    # ended days only, and only days still kept: from yesterday back (post-fix finding 4)
    most = min(REPORT_MAX_DAYS, settings.guest_retention_days - 1)
    if not is_id(TENANT_ID, args.tenant) or not is_id(LINK_ID, args.link) or not 1 <= args.days <= most:
        print(f"error: --tenant must be an org id, --link a link id and --days 1 to {most}", file=sys.stderr)
        return EXIT_USAGE
    generator = random.Random(args.seed)  # noqa: S311 - synthetic figures, not a secret
    today = date.fromisoformat(_now()[:10])
    try:
        store.check()
        with store.admin_transaction() as tx:
            stops = tx.guide_stops(args.tenant, args.link)
            rows: list[tuple[str, GuestEvent, str | None, int]] = []
            # days that have ended, the only ones a report shows: from yesterday back
            for back in range(1, args.days + 1):
                day = (today - timedelta(days=back)).isoformat()
                opened = generator.randint(0, 40)
                if opened:
                    rows.append((day, GuestEvent.OPENED, None, opened))
                for stop in stops:
                    viewed = generator.randint(0, opened) if opened else 0
                    if viewed:
                        rows.append((day, GuestEvent.LANDMARK_VIEWED, stop, viewed))
            written = tx.seed_guest_counts(
                args.tenant, args.link, rows, today.isoformat(), settings.guest_retention_days
            )
    except (PortalStoreError, PortalError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    print(
        f"{written} synthetic figures written for {args.link} over {args.days} days "
        "(origin synthetic; not tourists)"
    )
    return EXIT_OK


# ----- backup, restore and checks (tourism product T7) ------------------------------------------------------


def _store_path(settings: Settings) -> Path | None:
    if settings.portal_store_path is None:
        print("error: set EYE_OF_RA_PORTAL_STORE_PATH to the portal store", file=sys.stderr)
        return None
    return Path(settings.portal_store_path)


def _same_place(path: Path, place: Path) -> bool:
    """Whether ``path`` is ``place`` or lies under it, judged by the file system rather than by spelling:
    a long-path prefix, a network name of this machine or a different case still name the same folder (T7
    review B-F10). The nearest existing folder of ``path`` is compared with ``place``."""
    text = str(path)
    if text.startswith("\\\\?\\") and not text.startswith("\\\\?\\UNC\\"):
        path = Path(text[4:])
    candidate = path.resolve()
    for folder in (candidate, *candidate.parents):
        if folder.exists():
            try:
                return any(step.samefile(place) for step in (folder, *folder.parents))
            except OSError:
                return False
    return False


def _outside_tracked_files(path: Path) -> bool:
    """A backup holds the store's content: like the store, it is kept outside the repository or under one of
    its git-ignored binary directories (D-008)."""
    if not _same_place(path, REPOSITORY_ROOT):
        return True
    return any(_same_place(path, allowed) for allowed in IGNORED_BINARY_DIRS if allowed.exists())


def _print_report(report: StoreReport) -> None:
    print(f"schema version {report.schema_version}")
    for table, count in report.rows.items():
        print(f"  {table}: {count} rows")
    for note in report.notes:
        print(f"NOTE: {note}")
    for problem in report.problems:
        print(f"PROBLEM: {problem}")
    print("RESULT: OK" if report.ok else "RESULT: FAILED")


def _failure(exc: Exception) -> str:
    """The reason for the operator, without a local path (an operating-system error names the file)."""
    return str(exc) if isinstance(exc, MaintenanceError) else f"{type(exc).__name__}"


def cmd_portal_backup(args: argparse.Namespace, settings: Settings) -> int:
    store = _store_path(settings)
    if store is None:
        return EXIT_USAGE
    if not _outside_tracked_files(args.out):
        print(
            "error: a backup is kept outside the repository or under data/store or artifacts", file=sys.stderr
        )
        return EXIT_USAGE
    try:
        manifest = backup_store(store, args.out)
    except (MaintenanceError, OSError, sqlite3.Error) as exc:
        print(f"error: no backup was made: {_failure(exc)}", file=sys.stderr)
        return EXIT_FAILED
    print(
        f"backup written and verified: sha256 {manifest['sha256']}, {manifest['bytes']} bytes, not encrypted"
    )
    print(
        "keep the sha256 apart from the backup (not beside it): portal-restore requires it as --sha256, "
        "because a backup and its manifest can be changed together"
    )
    for table, count in manifest["rows"].items():
        print(f"  {table}: {count} rows")
    return EXIT_OK


def cmd_portal_restore(args: argparse.Namespace, settings: Settings) -> int:
    target = _store_path(settings)
    if target is None:
        return EXIT_USAGE
    try:
        restored = restore_store(args.source, target, args.sha256)
    except (MaintenanceError, OSError, sqlite3.Error) as exc:
        print(f"error: nothing was restored: {_failure(exc)}", file=sys.stderr)
        return EXIT_FAILED
    print("restored and verified (a new store; nothing was overwritten)")
    print(
        f"every session ended ({restored.sessions_ended} users): tokens issued before are void. The store "
        "is as it was at the backup: make again every change made since (members removed, users suspended, "
        "guides withdrawn), and change the development secret if one could have leaked"
    )
    _print_report(restored.report)
    return EXIT_OK


def cmd_portal_verify(args: argparse.Namespace, settings: Settings) -> int:
    path = args.file if args.file is not None else _store_path(settings)
    if path is None:
        return EXIT_USAGE
    try:
        report = verify_store(path)
    except (MaintenanceError, OSError, sqlite3.Error) as exc:
        print(f"error: {_failure(exc)}", file=sys.stderr)
        return EXIT_FAILED
    _print_report(report)
    return EXIT_OK if report.ok else EXIT_FAILED
