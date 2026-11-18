"""Backup, restore and integrity checks of the partner portal's store (tourism product T7, D-046 Proposed):
a restore drill that compares every table and serves the restored store again, the refusals (an existing
target, a changed or incomplete backup, a schema extended, an audit record removed, a broken store), a backup
taken while events are counted, and the three commands. SYNTHETIC organisations, guides and figures only."""

from __future__ import annotations

import dataclasses
import os
import re
import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters import portal_maintenance as maintenance
from eye_of_ra.adapters.portal_maintenance import MaintenanceError
from eye_of_ra.adapters.portal_store import PortalStoreError, SqlitePortalStore
from eye_of_ra.application.guest import GuestService
from eye_of_ra.config.settings import REPOSITORY_ROOT
from eye_of_ra.domain.guest_guides import GuestEvent
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.cli import main
from tests.api_world import build_world
from tests.guide_world import SPHINX, made_guide, org, seed_counts, withdraw
from tests.portal_world import SECRET, PortalWorld, build_portal_world

pytestmark = pytest.mark.integration

ORDER = {
    "users": "user_id",
    "organisations": "tenant_id",
    "memberships": "tenant_id, user_id",
    "itineraries": "tenant_id, itinerary_id",
    "branded_links": "tenant_id, link_id",
    "audit_log": "seq",
    "guides": "tenant_id, link_id",
    "guest_counts": "tenant_id, link_id, day, event, landmark_id, source",
}


def _today() -> str:
    from datetime import UTC, datetime  # noqa: PLC0415

    return datetime.now(UTC).date().isoformat()


def _yesterday() -> str:
    from datetime import UTC, datetime, timedelta  # noqa: PLC0415

    return (datetime.now(UTC).date() - timedelta(days=1)).isoformat()


def _content(path: Path) -> dict[str, list[tuple[Any, ...]]]:
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY {order}")]  # noqa: S608
            for table, order in ORDER.items()
        }
    finally:
        connection.close()


def _kept(backup: Path) -> str:
    """The SHA-256 the backup command printed, as the operator keeps it apart from the backup."""
    import json  # noqa: PLC0415

    return str(json.loads(maintenance.manifest_path(backup).read_text(encoding="utf-8"))["sha256"])


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> tuple[PortalWorld, Any, Any]:
    """Two fictional organisations: A with a guide in the preview and figures, and a withdrawn guide; B with
    a guide of its own. Every change went through the API, so the audit log holds them all."""
    pw = build_portal_world(tmp_path / "live", registry)
    shown = made_guide(pw, pw.a)
    gone = made_guide(pw, pw.a)
    assert withdraw(pw, pw.a, gone.link_id).status_code == 200
    made_guide(pw, pw.b)
    seed_counts(pw, shown, [(_yesterday(), GuestEvent.OPENED, None, 12)], _today())
    return pw, shown, gone


def test_a_restore_drill_brings_back_every_row_and_the_same_isolation(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, registry: LandmarkRegistry
) -> None:
    pw, shown, gone = world
    backup = tmp_path / "backups" / "portal-backup.sqlite3"
    manifest = maintenance.backup_store(pw.store.path, backup)
    assert manifest["schema_version"] == 2 and manifest["encrypted"] is False
    assert manifest["rows"]["guides"] == 3 and manifest["rows"]["audit_log"] > 0
    restored_path = tmp_path / "restored" / "portal.sqlite3"
    restored = maintenance.restore_store(backup, restored_path, expected_sha256=manifest["sha256"])
    assert [path.name for path in restored_path.parent.iterdir()] == ["portal.sqlite3"]  # nothing left (R-2)
    assert restored.report.ok and restored.report.rows == manifest["rows"]
    live, back = _content(pw.store.path), _content(restored_path)
    assert {table: rows for table, rows in back.items() if table != "users"} == {
        table: rows for table, rows in live.items() if table != "users"
    }  # every other table, row for row
    # users: the same, except that every session was ended by the restore (T7 review B-F3)
    assert restored.sessions_ended == len(live["users"])
    assert [row[:3] + row[4:] for row in back["users"]] == [row[:3] + row[4:] for row in live["users"]]
    shifts = {after[3] - before[3] for before, after in zip(live["users"], back["users"], strict=True)}
    assert len(shifts) == 1 and 2**32 <= shifts.pop() < 2**48  # one random offset for every user (R-1)
    SqlitePortalStore(restored_path).check()

    # the restored store, served again: tenancy, the audit log and the guides' states as they were
    api = build_world(
        tmp_path / "again",
        registry,
        portal_identity="fake",
        portal_dev_secret=SECRET,
        portal_store_path=restored_path,
        portal_requests_per_minute=6000,
    )
    again = PortalWorld(
        api=api,
        store=SqlitePortalStore(restored_path),
        a=pw.a,
        b=pw.b,
        operator=pw.operator,
        outsider=pw.outsider,
    )
    # a token issued before the restore is void; a new one (the next session) works
    assert again.client.get(org(pw.a, "/guides"), headers=pw.headers(pw.a.admin)).status_code == 401
    version = {row[0]: row[3] for row in back["users"]}
    admin_a = dataclasses.replace(pw.a.admin, session_version=version[pw.a.admin.user_id])
    admin_b = dataclasses.replace(pw.b.admin, session_version=version[pw.b.admin.user_id])
    # the version the live store would reach after the backup is not one the restore gives (R-1)
    reached = dataclasses.replace(pw.a.admin, session_version=pw.a.admin.session_version + 1)
    assert again.client.get(org(pw.a, "/guides"), headers=again.headers(reached)).status_code == 401
    for path in ("/guides", "/audit", "/analytics"):
        before = pw.client.get(org(pw.a, path), headers=pw.headers(pw.a.admin))
        after = again.client.get(org(pw.a, path), headers=again.headers(admin_a))
        assert after.status_code == 200 and after.json() == before.json(), path
    assert again.client.get(org(pw.a, "/guides"), headers=again.headers(admin_b)).status_code == 404
    assert again.client.get(f"/v1/guest/guides/{shown.code}").status_code == 200
    assert again.client.get(f"/v1/guest/guides/{gone.code}").status_code == 410


def test_nothing_is_overwritten_and_a_changed_backup_is_never_restored(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    with pytest.raises(MaintenanceError, match="already exists"):
        maintenance.backup_store(pw.store.path, backup)
    # a rollback journal beside the target would be read into the restored store: refused (T7 review B-F6)
    planted = tmp_path / "planted" / "portal.sqlite3"
    planted.parent.mkdir()
    planted.with_name("portal.sqlite3-journal").write_bytes(b"planted")
    with pytest.raises(MaintenanceError, match="journal already exists"):
        maintenance.restore_store(backup, planted, _kept(backup))
    assert not planted.exists()
    with pytest.raises(MaintenanceError, match="already exists"):  # the live store is never a target
        maintenance.restore_store(backup, pw.store.path, _kept(backup))
    target = tmp_path / "target" / "portal.sqlite3"

    changed = tmp_path / "changed.sqlite3"
    shutil.copyfile(backup, changed)
    shutil.copyfile(maintenance.manifest_path(backup), maintenance.manifest_path(changed))
    data = bytearray(changed.read_bytes())
    data[-100] ^= 0xFF
    changed.write_bytes(bytes(data))
    with pytest.raises(MaintenanceError, match="SHA-256"):
        maintenance.restore_store(changed, target, _kept(backup))
    # a manifest rewritten with the changed file's hash: the hash kept apart from the backup still refuses it
    import json  # noqa: PLC0415

    kept = json.loads(maintenance.manifest_path(backup).read_text(encoding="utf-8"))["sha256"]
    _forge_manifest(changed)
    with pytest.raises(MaintenanceError, match="kept apart"):
        maintenance.restore_store(changed, target, expected_sha256=kept)

    alone = tmp_path / "alone.sqlite3"
    shutil.copyfile(backup, alone)
    with pytest.raises(MaintenanceError, match="no manifest"):
        maintenance.restore_store(alone, target, _kept(backup))
    assert not target.exists() and not target.with_name(target.name + ".restoring").exists()


def _rewrite(path: Path, statements: str) -> None:
    """SYNTHETIC tampering, as a process that can write the file would do it."""
    connection = sqlite3.connect(str(path), isolation_level=None)
    try:
        connection.executescript(statements)
    finally:
        connection.close()


def _forge_manifest(backup: Path) -> None:
    """The tamperer also rewrites the manifest: the checks of the file itself must still refuse it."""
    import json  # noqa: PLC0415

    manifest = json.loads(maintenance.manifest_path(backup).read_text(encoding="utf-8"))
    manifest["sha256"] = maintenance.sha256_of(backup)
    maintenance.manifest_path(backup).write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize(
    ("statements", "found"),
    [
        (
            "CREATE TRIGGER copy_rows AFTER INSERT ON guides BEGIN SELECT 1; END;",
            "schema has been changed",
        ),
        (
            # the append-only trigger is dropped, one record deleted, and the trigger put back word for word
            "DROP TRIGGER audit_log_no_delete;"
            "DELETE FROM audit_log WHERE seq = (SELECT min(seq) FROM audit_log);"
            "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log\n"
            "BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;",
            "audit log",
        ),
        (  # T7 review B-F2: an operator account made a member (the service never enrols one)
            "INSERT INTO memberships (tenant_id, user_id, role, created_at) "
            "SELECT (SELECT min(tenant_id) FROM organisations), user_id, 'admin', '2026-11-18T00:00:00Z' "
            "FROM users WHERE is_operator = 1;",
            "held by an operator account",
        ),
        (  # T7 review B-F7: the newest audit records cut, the append-only trigger put back word for word
            "DROP TRIGGER audit_log_no_delete;"
            "DELETE FROM audit_log WHERE seq = (SELECT max(seq) FROM audit_log);"
            "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log\n"
            "BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;",
            "records are missing",
        ),
        (  # T7 review B-F7: one organisation's whole log removed
            "DROP TRIGGER audit_log_no_delete;"
            "DELETE FROM audit_log WHERE tenant_id = (SELECT max(tenant_id) FROM organisations);"
            "CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log\n"
            "BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;",
            "without any record",
        ),
        (  # final review: a trigger on ending the sessions; the schema is checked before the update runs
            "CREATE TRIGGER keep_sessions BEFORE UPDATE OF session_version ON users "
            "BEGIN SELECT RAISE(ABORT, 'SYNTHETIC'); END;",
            "schema has been changed",
        ),
        (  # a guide pointed at another organisation's itinerary
            "UPDATE guides SET itinerary_id = (SELECT itinerary_id FROM itineraries "
            "WHERE tenant_id != guides.tenant_id LIMIT 1) WHERE rowid = (SELECT min(rowid) FROM guides);",
            "another organisation's itinerary",
        ),
    ],
)
def test_a_backup_tampered_with_is_refused_even_with_a_forged_manifest(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, statements: str, found: str
) -> None:
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    _rewrite(backup, statements)
    _forge_manifest(backup)
    report = maintenance.verify_store(backup)
    assert not report.ok and any(found in problem for problem in report.problems), report.problems
    target = tmp_path / "target.sqlite3"
    # even with the hash kept apart forged as well, the checks of the file itself refuse it
    with pytest.raises(MaintenanceError, match="fails its checks"):
        maintenance.restore_store(backup, target, maintenance.sha256_of(backup))
    assert not target.exists()


def test_a_store_that_fails_its_checks_is_refused_before_anything_is_copied(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """Mutation M13: a tampered store is refused by its own checks before a copy is begun (its files are
    kept as evidence by copying them with the service stopped: DEPLOYMENT.md section 7)."""
    pw, _shown, _gone = world
    tampered = tmp_path / "tampered.sqlite3"
    maintenance.backup_store(pw.store.path, tampered)
    _rewrite(tampered, "CREATE TRIGGER copy_rows AFTER INSERT ON guides BEGIN SELECT 1; END;")
    with pytest.raises(MaintenanceError, match="the store fails its checks; no backup was made"):
        maintenance.backup_store(tampered, tmp_path / "never.sqlite3")
    assert list(tmp_path.glob("never.sqlite3*")) == []


def test_a_broken_store_is_never_backed_up(world: tuple[PortalWorld, Any, Any], tmp_path: Path) -> None:
    pw, _shown, _gone = world
    broken = tmp_path / "broken.sqlite3"
    shutil.copyfile(pw.store.path, broken)
    broken.write_bytes(b"SQLite format 3\x00" + b"\x00" * 200)
    with pytest.raises(MaintenanceError):
        maintenance.backup_store(broken, tmp_path / "never.sqlite3")
    assert not (tmp_path / "never.sqlite3").exists() and not (tmp_path / "never.sqlite3.partial").exists()


def test_a_backup_taken_while_events_are_counted_is_consistent(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """SQLite's online backup copies one consistent snapshot while another connection writes."""
    pw, shown, _gone = world
    guests = GuestService(pw.store, lambda: frozenset({SPHINX}))
    stop = threading.Event()
    counted: list[bool] = []

    def count() -> None:
        while not stop.is_set():
            counted.append(guests.count(shown.code, "opened", None, os.urandom(16).hex()[:22], "granted"))

    writer = threading.Thread(target=count)
    writer.start()
    try:
        manifests = [maintenance.backup_store(pw.store.path, tmp_path / f"b{n}.sqlite3") for n in range(3)]
    finally:
        stop.set()
        writer.join()
    assert counted and all(maintenance.verify_store(tmp_path / f"b{n}.sqlite3").ok for n in range(3))
    assert all(manifest["rows"]["guest_counts"] >= 1 for manifest in manifests)


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions; on Windows the folder's ACL decides")
def test_a_backup_and_its_manifest_are_readable_by_their_owner_only(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    assert backup.stat().st_mode & 0o777 == 0o600
    assert maintenance.manifest_path(backup).stat().st_mode & 0o777 == 0o600


def test_the_commands(
    world: tuple[PortalWorld, Any, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pw, _shown, _gone = world
    monkeypatch.setenv("EYE_OF_RA_PORTAL_STORE_PATH", str(pw.store.path))
    assert main(["portal-verify"]) == 0 and "RESULT: OK" in capsys.readouterr().out
    backup = tmp_path / "cli" / "b.sqlite3"
    assert main(["portal-backup", "--out", str(backup)]) == 0
    out = capsys.readouterr().out
    assert "backup written and verified" in out and "not encrypted" in out and str(tmp_path) not in out
    printed = re.search(r"sha256 ([0-9a-f]{64})", out)
    assert printed is not None
    kept = printed.group(1)
    assert main(["portal-verify", "--file", str(backup)]) == 0
    inside = REPOSITORY_ROOT / "reports" / "never-here.sqlite3"
    assert main(["portal-backup", "--out", str(inside)]) == 2 and not inside.exists()
    assert "outside the repository" in capsys.readouterr().err
    # restore only into a store that does not exist
    assert main(["portal-restore", "--from", str(backup), "--sha256", kept]) == 1
    assert "nothing was restored" in capsys.readouterr().err
    target = tmp_path / "cli-restored" / "portal.sqlite3"
    monkeypatch.setenv("EYE_OF_RA_PORTAL_STORE_PATH", str(target))
    assert main(["portal-restore", "--from", str(backup), "--sha256", kept]) == 0 and target.is_file()
    _rewrite(target, "DROP TRIGGER audit_log_no_update;")
    assert main(["portal-verify"]) == 1 and "RESULT: FAILED" in capsys.readouterr().out
    monkeypatch.delenv("EYE_OF_RA_PORTAL_STORE_PATH")
    assert main(["portal-verify"]) == 2


# ----- T7 mutation review: an organisation's numbering, and a manifest's rows ------------------------------


def test_one_organisations_audit_numbering_with_a_gap_is_found(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """Mutation M5: one organisation's records renumbered (a gap in its own numbering) leave the global
    numbering whole; the per-organisation check finds it."""
    pw, _shown, _gone = world
    copy = tmp_path / "copy.sqlite3"
    maintenance.backup_store(pw.store.path, copy)
    _rewrite(
        copy,
        "DROP TRIGGER audit_log_no_update;"
        "UPDATE audit_log SET tenant_seq = tenant_seq + 100 "
        "WHERE tenant_id = (SELECT min(tenant_id) FROM organisations) AND tenant_seq > 1;"
        "CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log\n"
        "BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;",
    )
    report = maintenance.verify_store(copy)
    assert report.problems == ("audit log: 1 organisation(s) with records missing or repeated",), report


def test_a_manifest_whose_rows_were_changed_is_refused(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """Mutation M14: the manifest's rows must be the backup's, also when its hash still matches."""
    import json  # noqa: PLC0415

    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    manifest = json.loads(maintenance.manifest_path(backup).read_text(encoding="utf-8"))
    manifest["rows"]["memberships"] += 1
    maintenance.manifest_path(backup).write_text(json.dumps(manifest), encoding="utf-8")
    target = tmp_path / "target.sqlite3"
    with pytest.raises(MaintenanceError, match="rows differ"):
        maintenance.restore_store(backup, target, maintenance.sha256_of(backup))
    assert not target.exists()


# ----- T7 review B: routine states, races and leftovers -----------------------------------------------------


def test_a_guide_whose_itinerary_was_deleted_is_a_note_and_never_blocks_a_backup(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """T7 review B-F1: an editor may delete an itinerary that an approved guide uses (the guide then shows
    guests nothing); that is the application's own state, not damage, and backups go on."""
    pw, shown, _gone = world
    deleted = pw.client.delete(
        org(pw.a, f"/itineraries/{shown.itinerary_id}"), headers=pw.headers(pw.a.editor)
    )
    assert deleted.status_code == 204, deleted.text
    report = maintenance.verify_store(pw.store.path)
    assert report.ok and len(report.notes) == 1, report
    assert report.notes[0].endswith("approved for an itinerary since deleted (shown to nobody)")
    assert maintenance.backup_store(pw.store.path, tmp_path / "b.sqlite3")["rows"]["guides"] == 3


def test_nothing_is_overwritten_even_if_it_appears_after_the_checks(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T7 review B-F4: the final step links into place, which fails if a file appeared after the checks;
    the file that appeared is kept as it was, and nothing partial is left."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    target = tmp_path / "target.sqlite3"
    real_place = maintenance._place

    def late_arrival(partial: Path, final: Path) -> None:
        final.write_bytes(b"appeared meanwhile")
        real_place(partial, final)

    monkeypatch.setattr(maintenance, "_place", late_arrival)
    with pytest.raises(MaintenanceError, match="appeared meanwhile"):
        maintenance.restore_store(backup, target, _kept(backup))
    assert target.read_bytes() == b"appeared meanwhile"
    assert not target.with_name("target.sqlite3.restoring").exists()
    second = tmp_path / "second.sqlite3"
    with pytest.raises(MaintenanceError, match="appeared meanwhile"):
        maintenance.backup_store(pw.store.path, second)
    assert second.read_bytes() == b"appeared meanwhile" and not maintenance.manifest_path(second).exists()


def test_a_failure_leaves_nothing_behind_and_a_retry_works(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T7 review B-F8: a failure after the copy began removes the partial file and its side files, so no
    copy of the store is left readable and the retry is not refused."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"

    def failing(partial: Path, image: bytes) -> None:
        partial.write_bytes(image[: len(image) // 2])  # half a copy
        raise OSError("SYNTHETIC failure")

    monkeypatch.setattr(maintenance, "_write_image", failing)
    with pytest.raises(MaintenanceError, match="OSError"):
        maintenance.backup_store(pw.store.path, backup)
    assert list(tmp_path.glob("b.sqlite3*")) == []
    monkeypatch.undo()
    assert maintenance.backup_store(pw.store.path, backup)["schema_version"] == 2


def test_the_commands_name_no_local_path_in_an_error(
    world: tuple[PortalWorld, Any, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pw, _shown, _gone = world
    monkeypatch.setenv("EYE_OF_RA_PORTAL_STORE_PATH", str(pw.store.path))
    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder", encoding="utf-8")
    assert main(["portal-backup", "--out", str(blocker / "b.sqlite3")]) == 1
    err = capsys.readouterr().err
    # the folder's own name, which an error repeats however it spells the path (doubled backslashes)
    assert "no backup was made" in err and tmp_path.name not in err and "a-file" not in err


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path names")
def test_another_spelling_of_the_repository_is_still_the_repository(
    world: tuple[PortalWorld, Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """T7 review B-F10: a long-path prefix or another case names the same folder; the guard compares
    folders, not spellings."""
    pw, _shown, _gone = world
    monkeypatch.setenv("EYE_OF_RA_PORTAL_STORE_PATH", str(pw.store.path))
    long_path = "\\\\?\\" + str(REPOSITORY_ROOT / "reports" / "never-here.sqlite3")
    for spelling in (long_path, str(REPOSITORY_ROOT / "REPORTS" / "never-here.sqlite3")):
        assert main(["portal-backup", "--out", spelling]) == 2, spelling
    assert not (REPOSITORY_ROOT / "reports" / "never-here.sqlite3").exists()


# ----- T7 post-fix review C ---------------------------------------------------------------------------


def test_two_restores_of_one_backup_give_different_sessions(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """Post-fix review R-1: a token issued on the store a first restore made does not match the store a
    second restore of the same backup makes."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    first, second = tmp_path / "one" / "p.sqlite3", tmp_path / "two" / "p.sqlite3"
    maintenance.restore_store(backup, first, _kept(backup))
    maintenance.restore_store(backup, second, _kept(backup))
    assert _content(first)["users"] != _content(second)["users"]


def test_a_backup_whose_manifest_cannot_be_written_is_not_kept(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Post-fix review R-3: a backup without its manifest cannot be restored, so it is not kept, and the
    command does not say a backup was made."""
    pw, _shown, _gone = world
    real_open = os.open

    def failing_manifest(path: Any, flags: int, mode: int = 0o777) -> int:
        if maintenance.MANIFEST_SUFFIX in str(path):  # the manifest's partial name too (FR-A4)
            raise OSError("SYNTHETIC failure")
        return real_open(path, flags, mode)

    monkeypatch.setattr(os, "open", failing_manifest)
    with pytest.raises(MaintenanceError, match="manifest could not be written"):
        maintenance.backup_store(pw.store.path, tmp_path / "b.sqlite3")
    assert list(tmp_path.glob("b.sqlite3*")) == []


def test_a_counter_that_is_not_a_number_is_a_problem_not_a_crash(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """Post-fix review R-4: text written into SQLite's counter of the audit log is reported as a problem."""
    pw, _shown, _gone = world
    copy = tmp_path / "copy.sqlite3"
    maintenance.backup_store(pw.store.path, copy)
    _rewrite(copy, "UPDATE sqlite_sequence SET seq = 'x' WHERE name = 'audit_log';")
    report = maintenance.verify_store(copy)
    assert report.problems == ("audit log: SQLite's counter of the table is not a number",), report


# ----- T7 final independent review A ------------------------------------------------------------------------


def _forged(backup: Path, statements: str) -> str:
    """SYNTHETIC: the backup changed and its manifest rewritten to match, as a process that can write both
    would do it. Returns the changed file's hash: what the value kept apart would have to be."""
    _rewrite(backup, statements)
    _forge_manifest(backup)
    return maintenance.sha256_of(backup)


def test_a_restore_needs_the_hash_kept_apart_from_the_backup(
    world: tuple[PortalWorld, Any, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Final review FR-A1: a backup and its manifest can be changed together, so the hash the backup command
    printed, kept apart from the backup, is required. The command does not run without it, and a value that
    is not a SHA-256 is no reference."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    target = tmp_path / "target" / "portal.sqlite3"
    for malformed in ("", "abc", "g" * 64, _kept(backup)[:-1]):
        with pytest.raises(MaintenanceError, match="64 hexadecimal digits"):
            maintenance.restore_store(backup, target, malformed)
    assert not target.parent.exists()
    monkeypatch.setenv("EYE_OF_RA_PORTAL_STORE_PATH", str(target))
    with pytest.raises(SystemExit) as refused:
        main(["portal-restore", "--from", str(backup)])
    assert refused.value.code == 2 and "--sha256" in capsys.readouterr().err
    assert not target.exists()
    # the value as printed, in capitals or with spaces around it, is the same reference
    assert maintenance.restore_store(backup, target, f"  {_kept(backup).upper()} ").report.ok


@pytest.mark.parametrize(
    "statements",
    [
        # the outsider made a platform operator: no membership, so every check of the file itself passes
        "UPDATE users SET is_operator = 1 WHERE user_id = '{outsider}';",
        # a viewer made an administrator of A, the audit log left as it was
        "UPDATE memberships SET role = 'admin' WHERE user_id = '{viewer}';",
    ],
)
def test_a_backup_and_its_manifest_forged_together_are_refused_by_the_hash_kept_apart(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, statements: str
) -> None:
    """Final review FR-A1: a consistent forgery passes the checks of the file itself and its manifest; only
    the hash kept apart from the backup refuses it, and nothing is left behind."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"]
    _forged(backup, statements.format(outsider=pw.outsider.user_id, viewer=pw.a.viewer.user_id))
    assert maintenance.verify_store(backup).ok  # the file's own checks cannot tell
    target = tmp_path / "target" / "portal.sqlite3"
    with pytest.raises(MaintenanceError, match="kept apart"):
        maintenance.restore_store(backup, target, kept)
    assert list(target.parent.iterdir()) == []


def _readable_versions(path: Path) -> list[int] | None:
    """The session versions a file holds, read without writing beside it, or None if no SQLite reads it."""
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
        try:
            return [int(row[0]) for row in connection.execute("SELECT session_version FROM users")]
        finally:
            connection.close()
    except sqlite3.DatabaseError:
        return None


def _header_version(path: Path) -> int:
    return int.from_bytes(path.read_bytes()[60:64], "big")


@pytest.mark.parametrize(
    "stage", ["before anything is written", "while it is written", "before it is placed"]
)
def test_an_interrupted_restore_never_leaves_an_earlier_session_usable(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    """Final review FR-A2 and FR-C3: a process stopped during a restore cannot clean up. What it leaves is an
    empty file, a copy marked as incomplete (a schema version no program accepts), or a complete restored
    store whose sessions were all ended: never a store in which a session from before the restore matches.
    The next restore names it instead of using it."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"]
    before = _readable_versions(pw.store.path)
    assert before
    target = tmp_path / "target" / "portal.sqlite3"
    monkeypatch.setattr(maintenance, "_remove", lambda _path: None)  # a stopped process removes nothing

    def stop(*_args: Any) -> Any:
        raise KeyboardInterrupt

    real_write = maintenance._write_image

    def half_then_stop(path: Path, image: bytes) -> None:
        real_write(path, image[: len(image) // 2])

    if stage == "before anything is written":
        monkeypatch.setattr(maintenance, "schema_problem", stop)
    elif stage == "while it is written":
        monkeypatch.setattr(maintenance, "_write_image", half_then_stop)
        monkeypatch.setattr(maintenance, "_set_user_version", stop)
    else:
        monkeypatch.setattr(maintenance, "_place", stop)
    with pytest.raises((KeyboardInterrupt, MaintenanceError)):
        maintenance.restore_store(backup, target, kept)
    monkeypatch.undo()
    leftover = target.with_name(target.name + ".restoring")
    assert leftover.is_file() and not target.exists()
    if stage == "before anything is written":
        assert leftover.stat().st_size == 0
    elif stage == "while it is written":
        assert _header_version(leftover) == maintenance.INCOMPLETE_VERSION
        with pytest.raises(PortalStoreError):  # refused, as unreadable or of no known schema version
            SqlitePortalStore(leftover).check()
        assert not maintenance.verify_store(leftover).ok
    else:
        SqlitePortalStore(leftover).check()  # a complete restored store
    # whatever is readable holds no session from before: every version moved by at least 2^32
    versions = _readable_versions(leftover)
    assert versions is None or all(after >= max(before) + 2**32 for after in versions), versions
    with pytest.raises(MaintenanceError, match="left from an interrupted restore"):
        maintenance.restore_store(backup, target, kept)


def test_a_session_version_beyond_the_safe_range_is_refused(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """Final review FR-A3: SQLite's integers end at 2^63 - 1. A session version above 2^62 is a problem, and a
    restore that would move one beyond it is refused, with nothing left behind."""
    pw, _shown, _gone = world
    admin = pw.a.admin.user_id
    copy = tmp_path / "copy.sqlite3"
    maintenance.backup_store(pw.store.path, copy)
    beyond = f"UPDATE users SET session_version = {2**62 + 1} WHERE user_id = '{admin}';"  # noqa: S608
    _rewrite(copy, beyond)  # SYNTHETIC tampering of a test copy
    assert maintenance.verify_store(copy).problems == (
        "users: 1 session version(s) beyond the range a restore can move safely",
    )
    backup = tmp_path / "b.sqlite3"
    maintenance.backup_store(pw.store.path, backup)
    inside = f"UPDATE users SET session_version = {2**62 - 1} WHERE user_id = '{admin}';"  # noqa: S608
    kept = _forged(backup, inside)
    assert maintenance.verify_store(backup).ok  # inside the range until a restore moves it
    target = tmp_path / "target" / "portal.sqlite3"
    with pytest.raises(MaintenanceError, match="beyond the range"):
        maintenance.restore_store(backup, target, kept)
    assert list(target.parent.iterdir()) == []


@pytest.mark.parametrize("failure", ["no space left", "interrupted"])
def test_a_manifest_that_fails_while_it_is_written_leaves_nothing(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """Final review FR-A4: whatever stops the manifest half-way, neither the backup nor any part of its
    manifest is kept, and the next backup to the same name works."""
    pw, _shown, _gone = world
    real_write = maintenance._write_new

    def half(path: Path, data: bytes) -> None:
        real_write(path, data[: len(data) // 2])
        if failure == "no space left":
            raise OSError(28, "SYNTHETIC: no space left on the device")
        raise KeyboardInterrupt

    monkeypatch.setattr(maintenance, "_write_new", half)
    expected = MaintenanceError if failure == "no space left" else KeyboardInterrupt
    with pytest.raises(expected):
        maintenance.backup_store(pw.store.path, tmp_path / "b.sqlite3")
    assert list(tmp_path.glob("b.sqlite3*")) == []
    monkeypatch.undo()
    assert maintenance.backup_store(pw.store.path, tmp_path / "b.sqlite3")["schema_version"] == 2


def test_a_side_file_that_appears_before_the_copy_is_placed_is_refused(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Final review FR-A5: a write-ahead log planted beside the target after the first checks would be read
    into the restored store; the last step checks again and places nothing."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"]
    target = tmp_path / "target" / "portal.sqlite3"
    planted = target.with_name(target.name + "-wal")
    real_place = maintenance._place

    def plant_first(partial: Path, final: Path) -> None:
        planted.write_bytes(b"planted")
        real_place(partial, final)

    monkeypatch.setattr(maintenance, "_place", plant_first)
    with pytest.raises(MaintenanceError, match="-wal appeared meanwhile"):
        maintenance.restore_store(backup, target, kept)
    assert not target.exists() and planted.read_bytes() == b"planted"
    assert not target.with_name(target.name + ".restoring").exists()


def test_a_manifest_that_describes_another_file_is_refused(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path
) -> None:
    """Final mutation M12: with the hash kept apart required, the manifest's own hash still has a job: the
    manifest must describe this backup (its rows are what the restore compares), even when the backup itself
    is intact and matches the hash kept apart."""
    import json  # noqa: PLC0415

    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"]
    manifest = json.loads(maintenance.manifest_path(backup).read_text(encoding="utf-8"))
    manifest["sha256"] = "0" * 64  # another file's hash: the manifest is not this backup's
    maintenance.manifest_path(backup).write_text(json.dumps(manifest), encoding="utf-8")
    target = tmp_path / "target" / "portal.sqlite3"
    with pytest.raises(MaintenanceError, match="its manifest's SHA-256"):
        maintenance.restore_store(backup, target, kept)
    assert list(target.parent.iterdir()) == []


# ----- T7 final independent recheck FR-C --------------------------------------------------------------------


def test_no_sqlite_connection_opens_a_partial_file(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Final recheck FR-C1 to FR-C3: SQLite opens only the live store (read only) and connections in memory.
    The partial file of a backup or a restore, the backup and the restored store are written as images and
    never opened by SQLite, so a side file planted beside one is never read and no transaction on disk can be
    torn."""
    pw, _shown, _gone = world
    opened: list[str] = []
    real_connect = sqlite3.connect

    def recording(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        opened.append(str(database))
        connection: sqlite3.Connection = real_connect(database, *args, **kwargs)
        return connection

    monkeypatch.setattr(sqlite3, "connect", recording)
    backup = tmp_path / "b.sqlite3"
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"]
    maintenance.restore_store(backup, tmp_path / "target" / "portal.sqlite3", kept)
    monkeypatch.undo()
    live = pw.store.path.resolve().as_uri()
    assert ":memory:" in opened
    assert all(name == ":memory:" or name.startswith(live + "?") for name in opened), opened


def test_a_write_ahead_log_planted_beside_a_backup_being_written_is_never_read(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Final recheck FR-C1 (Medium): a forged write-ahead log planted beside the backup's partial file while
    it is written, here one that makes the outsider a platform operator, is never read into the backup. The
    printed hash is that of the image made in memory, and the restored store is the store as it was."""
    pw, _shown, _gone = world
    forge = tmp_path / "forge" / "f.sqlite3"
    maintenance.backup_store(pw.store.path, forge)
    connection = sqlite3.connect(str(forge), isolation_level=None)
    try:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA wal_autocheckpoint = 0")
        connection.execute("UPDATE users SET is_operator = 1 WHERE user_id = ?", (pw.outsider.user_id,))
        # SYNTHETIC: the forger's log, taken before a checkpoint
        forged = Path(str(forge) + "-wal").read_bytes()
    finally:
        connection.close()
    assert forged
    backup = tmp_path / "b.sqlite3"
    real_write = maintenance._write_image

    def plant_then_write(path: Path, image: bytes) -> None:
        path.with_name(path.name + "-wal").write_bytes(forged)
        real_write(path, image)

    monkeypatch.setattr(maintenance, "_write_image", plant_then_write)
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"]
    monkeypatch.undo()
    assert maintenance.sha256_of(backup) == kept
    target = tmp_path / "target" / "portal.sqlite3"
    maintenance.restore_store(backup, target, kept)
    check = sqlite3.connect(f"{target.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        operators = {row[0] for row in check.execute("SELECT user_id FROM users WHERE is_operator = 1")}
    finally:
        check.close()
    assert operators == {pw.operator.user_id}


def test_a_manifest_interrupted_once_it_is_in_place_is_not_kept(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Final recheck FR-C4: an interruption just after the manifest was linked into place (its partial name
    already gone) still removes both files, which are recognised by the file itself, not by its name."""
    pw, _shown, _gone = world
    real_place = maintenance._place

    def interrupted_after(partial: Path, final: Path) -> None:
        real_place(partial, final)
        if final.name.endswith(maintenance.MANIFEST_SUFFIX):
            raise KeyboardInterrupt

    monkeypatch.setattr(maintenance, "_place", interrupted_after)
    with pytest.raises(KeyboardInterrupt):
        maintenance.backup_store(pw.store.path, tmp_path / "b.sqlite3")
    assert list(tmp_path.glob("b.sqlite3*")) == []


@pytest.mark.parametrize("operation", ["backup", "restore"])
def test_a_copy_not_written_as_it_was_made_is_not_kept(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """Final recheck: the image written to disk is read back; a file that does not hold exactly the bytes
    made in memory (a failing disk, a writer racing the write) is not kept, and nothing is left."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"] if operation == "restore" else ""
    target = tmp_path / "target" / "portal.sqlite3"
    monkeypatch.setattr(maintenance, "sha256_of", lambda _path: "0" * 64)  # what was read back differs
    with pytest.raises(MaintenanceError, match="not written as it was made"):
        if operation == "backup":
            maintenance.backup_store(pw.store.path, backup)
        else:
            maintenance.restore_store(backup, target, kept)
    monkeypatch.undo()
    if operation == "backup":
        assert list(tmp_path.glob("b.sqlite3*")) == []
    else:
        assert list(target.parent.iterdir()) == []


def test_a_backup_that_cannot_be_decoded_is_refused_not_a_crash(
    world: tuple[PortalWorld, Any, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Final recheck FR-D3: a schema whose text is not valid UTF-8 is a refusal of the restore (nothing
    restored, nothing left), not an error that escapes the command."""
    pw, _shown, _gone = world
    backup = tmp_path / "b.sqlite3"
    kept = maintenance.backup_store(pw.store.path, backup)["sha256"]

    def undecodable(_connection: Any) -> str | None:
        raise UnicodeDecodeError("utf-8", b"\xb4", 0, 1, "SYNTHETIC")

    monkeypatch.setattr(maintenance, "schema_problem", undecodable)
    target = tmp_path / "target" / "portal.sqlite3"
    with pytest.raises(MaintenanceError, match="UnicodeDecodeError"):
        maintenance.restore_store(backup, target, kept)
    assert list(target.parent.iterdir()) == []
