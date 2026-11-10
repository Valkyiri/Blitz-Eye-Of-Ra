"""The test-access ledger: the file that records every access to the frozen test split.

``open_test_access`` is the only place a ``FrozenSplitGrant`` is made. It refuses unless the preregistration
is well formed, its fingerprints equal the code and data on disk, and the ledger holds no earlier access; it
writes the start of the run to the ledger *before* it returns the grant, so an access that crashes is still
on record. ``close_test_access`` records the outcome. Nothing here deletes or rewrites the entry of another
run, and an unreadable ledger refuses (fail closed).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from eye_of_ra.domain.split_access import (
    LEDGER_FORMAT,
    PURPOSE_GATE3,
    FrozenSplitGrant,
    SplitAccessError,
    finish_entry,
    frozen_differences,
    ledger_problems,
    preregistration_problems,
    start_entry,
)

PROTOCOL_NOTE: Final = (
    "Record of accesses to the frozen test split. One Gate 3 run is permitted; an entry of any status "
    "closes the split. The reserved holdout split is never accessed."
)


def read_ledger(path: Path) -> list[dict[str, Any]]:
    """The entries of the ledger; none when the file does not exist yet."""
    if not path.exists():
        return []
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        entries = document["entries"]
        if document.get("format_version") != LEDGER_FORMAT or not isinstance(entries, list):
            raise ValueError("unknown ledger format")
        return [dict(entry) for entry in entries]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SplitAccessError(f"the test-access ledger {path} cannot be read: {exc}") from exc


def read_preregistration(path: Path) -> tuple[dict[str, Any], str]:
    """The preregistration document and the SHA-256 of the file's bytes."""
    try:
        raw = path.read_bytes()
        document = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise SplitAccessError(f"the preregistration {path} cannot be read: {exc}") from exc
    if not isinstance(document, dict):
        raise SplitAccessError(f"the preregistration {path} is not an object")
    return document, hashlib.sha256(raw).hexdigest()


def open_test_access(
    ledger: Path,
    preregistration: Path,
    *,
    run_id: str,
    command: str,
    current: Mapping[str, str],
    started_at: str,
    details: Mapping[str, Any] | None = None,
) -> FrozenSplitGrant:
    """Check the protocol, record the start of the run, and only then hand out the grant."""
    document, digest = read_preregistration(preregistration)
    problems = preregistration_problems(document)
    if not problems:
        problems += frozen_differences(document, current)
    earlier = read_ledger(ledger)
    problems += ledger_problems(earlier)
    if not earlier and ledger.exists():
        problems.append(f"the ledger {ledger} exists without an entry: it is not created twice")
    if problems:
        raise SplitAccessError("test access refused: " + "; ".join(problems))
    grant = FrozenSplitGrant(run_id=run_id, purpose=PURPOSE_GATE3, preregistration_sha256=digest)
    entry = start_entry(
        grant,
        started_at=started_at,
        command=command,
        details={"preregistration": preregistration.as_posix(), **dict(details or {})},
    )
    _create(ledger, [entry])
    return grant


def close_test_access(
    ledger: Path, grant: FrozenSplitGrant, status: str, *, finished_at: str, details: Mapping[str, Any]
) -> dict[str, Any]:
    """Record how the run ended. The entry of the run must be open."""
    entries = read_ledger(ledger)
    for index, entry in enumerate(entries):
        if entry.get("run_id") == grant.run_id:
            entries[index] = finish_entry(entry, status, finished_at=finished_at, details=details)
            _write(ledger, entries)
            return entries[index]
    raise SplitAccessError(f"run {grant.run_id} is not in the ledger {ledger}")


def _create(path: Path, entries: list[dict[str, Any]]) -> None:
    """Write the first entry of a ledger that must not exist yet. Creation is exclusive: of two runs
    started at the same moment only one gets the file, and the other is refused."""
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"format_version": LEDGER_FORMAT, "note": PROTOCOL_NOTE, "entries": entries}
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(document, ensure_ascii=False, indent=2) + "\n")
    except FileExistsError as exc:
        raise SplitAccessError(f"test access refused: the ledger {path} was opened by another run") from exc


def _write(path: Path, entries: list[dict[str, Any]]) -> None:
    document = {"format_version": LEDGER_FORMAT, "note": PROTOCOL_NOTE, "entries": entries}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    temporary.replace(path)
