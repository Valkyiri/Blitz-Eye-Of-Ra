"""A SYNTHETIC partner portal for the T5 tests: two fictional organisations, A and B, each with an
administrator, an editor and a viewer; a platform operator; and an outsider who belongs to neither. Every
name is made up. The HTTP service is the synthetic one of ``tests/api_world.py`` with the development
identity turned on, over a temporary SQLite store."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from eye_of_ra.adapters.portal_store import SqlitePortalStore
from eye_of_ra.domain.dev_tokens import issue
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.tenancy import Role, User
from tests.api_world import ApiWorld, build_world

SECRET = "synthetic-portal-secret-for-tests-only-0123456789"  # noqa: S105 - synthetic, tests only
SEED_TIME = "2026-11-17T00:00:00Z"


@dataclass
class Tenant:
    tenant_id: str
    admin: User
    editor: User
    viewer: User

    def by_role(self, role: Role) -> User:
        return {Role.ADMIN: self.admin, Role.EDITOR: self.editor, Role.VIEWER: self.viewer}[role]


@dataclass
class PortalWorld:
    api: ApiWorld
    store: SqlitePortalStore
    a: Tenant
    b: Tenant
    operator: User
    outsider: User
    versions: dict[str, int] = field(default_factory=dict)

    @property
    def client(self) -> Any:
        return self.api.client

    def token(
        self, user: User, *, minutes: int = 10, version: int | None = None, secret: str = SECRET
    ) -> str:
        return issue(
            secret.encode("utf-8"),
            user.user_id,
            version if version is not None else user.session_version,
            now=int(time.time()),
            minutes=minutes,
        )

    def headers(self, user: User, **options: Any) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token(user, **options)}"}


def seed(store: SqlitePortalStore) -> tuple[Tenant, Tenant, User, User]:
    with store.admin_transaction() as tx:
        operator = tx.add_user("Synthetic operator", operator=True, now=SEED_TIME)
        outsider = tx.add_user("Synthetic outsider", now=SEED_TIME)
        tenants = []
        for letter in ("A", "B"):
            admin = tx.add_user(f"Synthetic admin {letter}", now=SEED_TIME)
            editor = tx.add_user(f"Synthetic editor {letter}", now=SEED_TIME)
            viewer = tx.add_user(f"Synthetic viewer {letter}", now=SEED_TIME)
            tenant_id = tx.seed_organisation(
                f"Synthetic Tours {letter} (fictional)",
                [(admin.user_id, Role.ADMIN), (editor.user_id, Role.EDITOR), (viewer.user_id, Role.VIEWER)],
                SEED_TIME,
            )
            tenants.append(Tenant(tenant_id, admin, editor, viewer))
    return tenants[0], tenants[1], operator, outsider


def build_portal_world(tmp_path: Path, registry: LandmarkRegistry, **settings: Any) -> PortalWorld:
    store = SqlitePortalStore(tmp_path / "portal" / "portal.sqlite3")
    store.initialise()
    a, b, operator, outsider = seed(store)
    options: dict[str, Any] = {
        "portal_identity": "fake",
        "portal_dev_secret": SECRET,
        "portal_store_path": store.path,
        "portal_requests_per_minute": 6000,
        "portal_writes_per_minute": 600,
    }
    options.update(settings)
    api = build_world(tmp_path, registry, **options)
    return PortalWorld(api=api, store=store, a=a, b=b, operator=operator, outsider=outsider)
