"""Partner portal commands (tourism product T5, D-044): development and synthetic data only.

- ``portal-init`` creates the portal's SQLite store at ``EYE_OF_RA_PORTAL_STORE_PATH`` (or checks one);
- ``portal-seed-synthetic`` fills an empty store with fictional organisations and users, labelled as such;
- ``portal-add-user`` adds one fictional development user (no e-mail, no password, no invitation);
- ``portal-user-status`` suspends or reactivates a user, which voids every token issued to them before;
- ``portal-dev-token`` prints a development token for a user. It is the only way to obtain one: no HTTP route
  issues tokens. It needs ``EYE_OF_RA_PORTAL_IDENTITY=fake`` and the secret, on this machine;
- ``portal-seed-guest-counts`` writes SYNTHETIC figures for an approved guest guide (tourism product T6), of
  origin ``synthetic``, so that the partner page's figures can be tried without any visitor.

None of this is production identity (D-Q34 and D-Q42 stay OPEN), and no figure describes tourists (D-Q45).
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from datetime import date, timedelta
from typing import Any, Final

from eye_of_ra.adapters.portal_store import SCHEMA_VERSION, PortalStoreError, SqlitePortalStore
from eye_of_ra.config.settings import Settings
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
