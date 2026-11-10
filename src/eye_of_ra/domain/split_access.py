"""Access rules for the frozen evaluation splits (Milestone 9, D-033).

Two splits are protected:

- ``holdout`` is reserved through Milestone 12. Every scoring path refuses it, with or without a grant.
- ``test`` is scored by the Gate 3 batch only, once. A scoring path accepts it only together with a
  ``FrozenSplitGrant``, and the only code that issues one is the ledger adapter, after it has checked the
  preregistration against the code and data on disk and has written the start of the run to the ledger.

The rules here are pure; reading and writing the ledger file is the adapter's job.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.records import Split

PURPOSE_GATE3: Final = "gate3_final"
"""The one purpose a grant is issued for: the preregistered Gate 3 batch on the frozen test split."""
STATUS_STARTED: Final = "started"
STATUS_COMPLETED: Final = "completed"
STATUS_FAILED: Final = "failed"
LEDGER_FORMAT: Final = 1
_SHA256_LENGTH: Final = 64

FROZEN_FIELDS: Final = (
    "source_snapshot_sha256",
    "evaluation_inputs_sha256",
    "manifest_sha256",
    "calibration_sha256",
)
"""What a preregistration freezes by fingerprint; each is compared with the disk before a grant."""
PREREGISTRATION_FIELDS: Final = (
    "format_version",
    "registered_at",
    "purpose",
    "dataset_version",
    "slice_id",
    "evaluation_split",
    "frozen",
    "plan",
    "command",
)


class SplitAccessError(DomainError):
    """A protected split was asked for without the right to read it, or the protocol was not followed."""


@dataclass(frozen=True, slots=True)
class FrozenSplitGrant:
    """The right to score the frozen test split in one recorded run. Issued by the ledger adapter only."""

    run_id: str
    purpose: str
    preregistration_sha256: str

    def __post_init__(self) -> None:
        if not self.run_id or not self.preregistration_sha256:
            raise SplitAccessError("a grant names its run and its preregistration")
        if self.purpose != PURPOSE_GATE3:
            raise SplitAccessError(f"no grant is issued for the purpose {self.purpose!r}")


def protected(splits: Iterable[Split | str]) -> set[Split]:
    """The protected splits among ``splits``."""
    return {Split(split) for split in splits} & {Split.TEST, Split.HOLDOUT}


def require_access(splits: Iterable[Split | str], grant: FrozenSplitGrant | None = None) -> None:
    """Refuse ``holdout`` always, and ``test`` unless ``grant`` is given."""
    wanted = protected(splits)
    if Split.HOLDOUT in wanted:
        raise SplitAccessError(
            "the holdout split is reserved through Milestone 12: it is never read, scored or inspected"
        )
    if Split.TEST in wanted and grant is None:
        raise SplitAccessError(
            "the frozen test split is scored only by the preregistered Gate 3 batch (eye-of-ra "
            "gate3-evaluate --final), once; use val or calib for development"
        )


def preregistration_problems(document: Mapping[str, Any]) -> list[str]:
    """What is wrong with a preregistration document; empty when it can authorise a run."""
    problems = [f"missing field: {name}" for name in PREREGISTRATION_FIELDS if name not in document]
    if problems:
        return problems
    if document["purpose"] != PURPOSE_GATE3:
        problems.append(f"purpose is {document['purpose']!r}, not {PURPOSE_GATE3!r}")
    if document["evaluation_split"] != Split.TEST.value:
        problems.append("a preregistration names the test split as its evaluation split")
    frozen = document["frozen"]
    if not isinstance(frozen, Mapping):
        return [*problems, "frozen is not an object"]
    for name in FROZEN_FIELDS:
        value = frozen.get(name)
        if not isinstance(value, str) or len(value) != _SHA256_LENGTH:
            problems.append(f"frozen.{name} is not a SHA-256")
    plan = document["plan"]
    if not isinstance(plan, Mapping) or not plan:
        problems.append("plan is empty")
    return problems


def frozen_differences(document: Mapping[str, Any], current: Mapping[str, str]) -> list[str]:
    """Fingerprints that differ between the preregistration and the code and data on disk now."""
    frozen = document.get("frozen", {})
    return [
        f"{name}: preregistered {str(frozen.get(name))[:12]}, now {str(current.get(name))[:12]}"
        for name in FROZEN_FIELDS
        if frozen.get(name) != current.get(name)
    ]


def ledger_problems(entries: Sequence[Mapping[str, Any]]) -> list[str]:
    """Why a new run may not start: any earlier access, whatever its outcome, closes the test split."""
    return [
        (
            f"the frozen test split was already accessed by run {entry.get('run_id')} "
            f"({entry.get('status')}, started {entry.get('started_at')}): it is not evaluated again"
        )
        for entry in entries
    ]


def start_entry(
    grant: FrozenSplitGrant, *, started_at: str, command: str, details: Mapping[str, Any]
) -> dict[str, Any]:
    """The ledger entry written before any test record is read."""
    return {
        "run_id": grant.run_id,
        "purpose": grant.purpose,
        "preregistration_sha256": grant.preregistration_sha256,
        "status": STATUS_STARTED,
        "started_at": started_at,
        "finished_at": None,
        "command": command,
        **dict(details),
    }


def finish_entry(
    entry: Mapping[str, Any], status: str, *, finished_at: str, details: Mapping[str, Any]
) -> dict[str, Any]:
    """The same entry, closed. A run is closed once; a failed run stays failed."""
    if status not in (STATUS_COMPLETED, STATUS_FAILED):
        raise SplitAccessError(f"a run is closed as completed or failed, not {status!r}")
    if entry.get("status") != STATUS_STARTED:
        raise SplitAccessError(f"run {entry.get('run_id')} is already closed ({entry.get('status')})")
    return {**dict(entry), "status": status, "finished_at": finished_at, **dict(details)}
