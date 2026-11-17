"""The partner portal's commands (tourism product T5): the store is created and seeded with SYNTHETIC
organisations and users on the command line, and development tokens come only from the command line."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest

from eye_of_ra.domain.dev_tokens import verify
from eye_of_ra.domain.tenancy import UnauthenticatedError
from eye_of_ra.interfaces.cli import main

pytestmark = pytest.mark.integration

SECRET = "synthetic-cli-secret-for-tests-only-0123456789"  # noqa: S105 - synthetic, tests only


@pytest.fixture
def portal_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    store = tmp_path / "portal" / "portal.sqlite3"
    monkeypatch.setenv("EYE_OF_RA_PORTAL_IDENTITY", "fake")
    monkeypatch.setenv("EYE_OF_RA_PORTAL_DEV_SECRET", SECRET)
    monkeypatch.setenv("EYE_OF_RA_PORTAL_STORE_PATH", str(store))
    return store


def test_the_commands_refuse_to_run_while_the_portal_is_off(capsys: pytest.CaptureFixture[str]) -> None:
    for command in (
        ["portal-init"],
        ["portal-seed-synthetic"],
        ["portal-dev-token", "--user", "usr_" + "0" * 16],
    ):
        assert main(command) == 2
        assert "the partner portal is off" in capsys.readouterr().err


def test_init_seed_token_and_suspension(portal_env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["portal-dev-token", "--user", "usr_" + "0" * 16]) == 1  # no store yet: no token
    capsys.readouterr()
    assert main(["portal-init"]) == 0 and portal_env.is_file()
    assert main(["portal-init"]) == 0  # an existing store of this schema is only checked
    capsys.readouterr()
    assert main(["portal-seed-synthetic"]) == 0
    seeded = capsys.readouterr().out
    assert "(fictional)" in seeded and "platform operator" in seeded
    assert main(["portal-seed-synthetic"]) == 1  # only an empty store is seeded
    capsys.readouterr()
    user = re.findall(r"(usr_[0-9a-f]{16})\s+Synthetic admin A", seeded)[0]
    assert main(["portal-dev-token", "--user", user, "--minutes", "5"]) == 0
    token = capsys.readouterr().out.strip()
    principal = verify(SECRET.encode(), token, now=int(time.time()), max_minutes=60)
    assert principal.user_id == user and principal.session_version == 1
    for minutes in ("0", "481", "61"):
        assert main(["portal-dev-token", "--user", user, "--minutes", minutes]) == 2
    capsys.readouterr()
    assert main(["portal-user-status", "--user", user, "--status", "suspended"]) == 0
    assert "tokens issued before are void" in capsys.readouterr().out
    assert main(["portal-dev-token", "--user", user]) == 1  # a suspended user gets no token
    assert main(["portal-user-status", "--user", user, "--status", "active"]) == 0
    capsys.readouterr()
    assert main(["portal-dev-token", "--user", user]) == 0
    fresh = verify(SECRET.encode(), capsys.readouterr().out.strip(), now=int(time.time()), max_minutes=60)
    assert fresh.session_version == 3  # suspended, then reactivated: two new generations
    with pytest.raises(UnauthenticatedError):
        verify(b"another-synthetic-secret-of-enough-length", token, now=int(time.time()), max_minutes=60)


def test_a_development_user_is_added_without_any_credential(
    portal_env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["portal-init"]) == 0
    capsys.readouterr()
    assert main(["portal-add-user", "--name", "Synthetic guide"]) == 0
    line = capsys.readouterr().out
    assert re.match(r"usr_[0-9a-f]{16}  Synthetic guide\n", line)
    assert main(["portal-add-user", "--name", "bad" + chr(0x202E) + "name"]) == 1
