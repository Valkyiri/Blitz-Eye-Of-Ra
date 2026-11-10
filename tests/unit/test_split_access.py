"""Test-access protocol (D-033): the holdout is always refused, the test split needs a grant, and a grant
is issued once, by the ledger, against a preregistration that matches the disk. All data is SYNTHETIC."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from eye_of_ra.adapters import split_access_ledger
from eye_of_ra.adapters.embeddings_io import (
    cached_image_ids,
    load_embedding_subset,
    load_embeddings,
    save_embeddings,
)
from eye_of_ra.adapters.split_access_ledger import (
    close_test_access,
    open_test_access,
    read_ledger,
    read_preregistration,
)
from eye_of_ra.domain.embeddings import EmbeddingSet
from eye_of_ra.domain.records import Split
from eye_of_ra.domain.split_access import (
    FROZEN_FIELDS,
    PURPOSE_GATE3,
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_STARTED,
    FrozenSplitGrant,
    SplitAccessError,
    finish_entry,
    frozen_differences,
    ledger_problems,
    preregistration_problems,
    protected,
    require_access,
    start_entry,
)
from tests.synthetic import synthetic_grant, synthetic_sha256

SOURCE_ROOT = Path(__file__).resolve().parents[2] / "src" / "eye_of_ra"


def _fingerprints(seed: str = "a") -> dict[str, str]:
    return {name: synthetic_sha256(f"{seed}:{name}") for name in FROZEN_FIELDS}


def _preregistration(tmp_path: Path, **changes: Any) -> Path:
    document: dict[str, Any] = {
        "format_version": 1,
        "registered_at": "2026-11-10T00:00:00Z",
        "purpose": PURPOSE_GATE3,
        "dataset_version": "9.9.9",
        "slice_id": "slice-synthetic",
        "evaluation_split": "test",
        "frozen": _fingerprints(),
        "plan": {"version": "synthetic"},
        "command": "synthetic",
    }
    document.update(changes)
    path = tmp_path / "preregistration.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _open(tmp_path: Path, preregistration: Path, run_id: str = "run-1", **current: str) -> FrozenSplitGrant:
    return open_test_access(
        tmp_path / "ledger.json",
        preregistration,
        run_id=run_id,
        command="synthetic",
        current={**_fingerprints(), **current},
        started_at="2026-11-10T01:00:00Z",
    )


def test_the_holdout_is_refused_with_or_without_a_grant_and_the_test_split_needs_one() -> None:
    assert protected(["val", Split.TEST, "holdout"]) == {Split.TEST, Split.HOLDOUT}
    require_access([Split.VAL, Split.CALIB, Split.GALLERY])
    require_access([Split.TEST], synthetic_grant())
    with pytest.raises(SplitAccessError, match="frozen test split"):
        require_access([Split.VAL, Split.TEST])
    for grant in (None, synthetic_grant()):
        with pytest.raises(SplitAccessError, match="holdout"):
            require_access([Split.HOLDOUT], grant)
        with pytest.raises(SplitAccessError, match="holdout"):
            require_access(["test", "holdout"], grant)
    with pytest.raises(ValueError, match="not a valid Split"):
        require_access(["nonsense"])


def test_a_grant_names_its_run_and_exists_for_one_purpose_only() -> None:
    grant = synthetic_grant("run-7")
    assert grant.run_id == "run-7" and grant.purpose == PURPOSE_GATE3
    with pytest.raises(SplitAccessError, match="purpose"):
        FrozenSplitGrant("run", "tuning", synthetic_sha256("p"))
    with pytest.raises(SplitAccessError, match="names its run"):
        FrozenSplitGrant("", PURPOSE_GATE3, synthetic_sha256("p"))


def test_only_the_ledger_adapter_constructs_a_grant() -> None:
    """Every other module receives a grant; none makes one. Checked on the source text of the package."""
    makers = [
        path.relative_to(SOURCE_ROOT).as_posix()
        for path in sorted(SOURCE_ROOT.rglob("*.py"))
        if re.search(r"\bFrozenSplitGrant\(", path.read_text(encoding="utf-8"))
    ]
    assert makers == ["adapters/split_access_ledger.py"]


def test_a_preregistration_is_checked_field_by_field() -> None:
    good = json.loads(_preregistration_text())
    assert preregistration_problems(good) == []
    assert preregistration_problems({}) and "missing field: frozen" in preregistration_problems({})
    assert any("purpose" in item for item in preregistration_problems({**good, "purpose": "tuning"}))
    assert any("test split" in item for item in preregistration_problems({**good, "evaluation_split": "val"}))
    assert any("plan is empty" in item for item in preregistration_problems({**good, "plan": {}}))
    short = {**good, "frozen": {**good["frozen"], "manifest_sha256": "abc"}}
    assert preregistration_problems(short) == ["frozen.manifest_sha256 is not a SHA-256"]
    assert frozen_differences(good, _fingerprints()) == []
    changed = {**_fingerprints(), "source_snapshot_sha256": synthetic_sha256("edited")}
    assert [item.split(":")[0] for item in frozen_differences(good, changed)] == ["source_snapshot_sha256"]


def _preregistration_text() -> str:
    return json.dumps(
        {
            "format_version": 1,
            "registered_at": "t",
            "purpose": PURPOSE_GATE3,
            "dataset_version": "9.9.9",
            "slice_id": "s",
            "evaluation_split": "test",
            "frozen": _fingerprints(),
            "plan": {"version": "synthetic"},
            "command": "c",
        }
    )


def test_access_is_recorded_before_the_grant_and_granted_once(tmp_path: Path) -> None:
    preregistration = _preregistration(tmp_path)
    ledger = tmp_path / "ledger.json"
    assert read_ledger(ledger) == []
    grant = _open(tmp_path, preregistration)
    _document, digest = read_preregistration(preregistration)
    assert grant.preregistration_sha256 == digest
    entries = read_ledger(ledger)  # the start is on disk although nothing was evaluated yet
    assert len(entries) == 1 and entries[0]["status"] == STATUS_STARTED and entries[0]["run_id"] == "run-1"
    assert entries[0]["finished_at"] is None and entries[0]["preregistration_sha256"] == digest
    with pytest.raises(SplitAccessError, match="already accessed by run run-1"):
        _open(tmp_path, preregistration, run_id="run-2")
    closed = close_test_access(
        ledger, grant, STATUS_COMPLETED, finished_at="2026-11-10T02:00:00Z", details={"stages_completed": 5}
    )
    assert closed["status"] == STATUS_COMPLETED and closed["stages_completed"] == 5
    with pytest.raises(SplitAccessError, match="already accessed"):
        _open(tmp_path, preregistration, run_id="run-3")
    with pytest.raises(SplitAccessError, match="already closed"):
        close_test_access(ledger, grant, STATUS_FAILED, finished_at="t", details={})
    assert [entry["run_id"] for entry in read_ledger(ledger)] == ["run-1"]


def test_a_failed_run_closes_the_test_split_as_well(tmp_path: Path) -> None:
    preregistration = _preregistration(tmp_path)
    ledger = tmp_path / "ledger.json"
    grant = _open(tmp_path, preregistration)
    close_test_access(ledger, grant, STATUS_FAILED, finished_at="t", details={"error": "synthetic failure"})
    assert read_ledger(ledger)[0]["status"] == STATUS_FAILED
    with pytest.raises(SplitAccessError, match=r"already accessed by run run-1 \(failed"):
        _open(tmp_path, preregistration, run_id="run-2")


def test_access_is_refused_without_a_trace_when_the_preregistration_does_not_match(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.json"
    with pytest.raises(SplitAccessError, match="source_snapshot_sha256"):
        _open(tmp_path, _preregistration(tmp_path), source_snapshot_sha256=synthetic_sha256("edited code"))
    with pytest.raises(SplitAccessError, match="evaluation_inputs_sha256"):
        _open(tmp_path, _preregistration(tmp_path), evaluation_inputs_sha256=synthetic_sha256("new data"))
    with pytest.raises(SplitAccessError, match="purpose"):
        _open(tmp_path, _preregistration(tmp_path, purpose="exploration"))
    with pytest.raises(SplitAccessError, match="cannot be read"):
        _open(tmp_path, tmp_path / "absent.json")
    assert not ledger.exists()  # a refusal reads no test record, so it is not an access


def test_an_unreadable_ledger_refuses(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.json"
    ledger.write_text("{not json", encoding="utf-8")
    with pytest.raises(SplitAccessError, match="cannot be read"):
        read_ledger(ledger)
    with pytest.raises(SplitAccessError, match="cannot be read"):
        _open(tmp_path, _preregistration(tmp_path))
    ledger.write_text(json.dumps({"format_version": 99, "entries": []}), encoding="utf-8")
    with pytest.raises(SplitAccessError, match="unknown ledger format"):
        read_ledger(ledger)


def test_the_ledger_is_created_exclusively(tmp_path: Path) -> None:
    """Of two runs that start together only one creates the ledger; a ledger file without an entry is not
    a licence to create it again."""
    ledger = tmp_path / "ledger.json"
    entry = start_entry(synthetic_grant(), started_at="t0", command="c", details={})
    split_access_ledger._create(ledger, [entry])
    with pytest.raises(SplitAccessError, match="opened by another run"):
        split_access_ledger._create(ledger, [entry])
    assert len(read_ledger(ledger)) == 1
    empty = tmp_path / "empty" / "ledger.json"
    empty.parent.mkdir()
    empty.write_text(json.dumps({"format_version": 1, "entries": []}), encoding="utf-8")
    with pytest.raises(SplitAccessError, match="exists without an entry"):
        open_test_access(
            empty,
            _preregistration(tmp_path),
            run_id="run-1",
            command="synthetic",
            current=_fingerprints(),
            started_at="t",
        )


def test_ledger_entries_are_closed_once_and_only_as_completed_or_failed() -> None:
    entry = start_entry(synthetic_grant(), started_at="t0", command="c", details={"dataset_version": "9"})
    assert entry["status"] == STATUS_STARTED and entry["dataset_version"] == "9"
    assert ledger_problems([]) == [] and len(ledger_problems([entry])) == 1
    with pytest.raises(SplitAccessError, match="completed or failed"):
        finish_entry(entry, STATUS_STARTED, finished_at="t1", details={})
    done = finish_entry(entry, STATUS_COMPLETED, finished_at="t1", details={})
    with pytest.raises(SplitAccessError, match="already closed"):
        finish_entry(done, STATUS_FAILED, finished_at="t2", details={})
    with pytest.raises(SplitAccessError, match="not in the ledger"):
        close_test_access(
            Path("absent-ledger.json"), synthetic_grant(), STATUS_FAILED, finished_at="t", details={}
        )


def test_the_embedding_cache_is_loaded_for_the_wanted_images_only(tmp_path: Path) -> None:
    """The cache holds every image of a dataset, the holdout included; an evaluation loads its own rows."""
    ids = [f"img_{index:04d}" for index in range(6)]
    vectors = [tuple(float(index == column) for column in range(4)) for index in range(6)]
    save_embeddings(tmp_path, EmbeddingSet("fake:model", ids, vectors, seconds_per_image=0.1))
    everything = load_embeddings(tmp_path, "fake:model")
    assert everything.image_ids == ids
    wanted = {"img_0001", "img_0004", "img_9999"}
    subset = load_embedding_subset(tmp_path, "fake:model", wanted)
    assert subset.image_ids == ["img_0001", "img_0004"] and subset.model_id == "fake:model"
    assert np.allclose(subset.vectors, [vectors[1], vectors[4]])
    assert set(subset.as_mapping()) == {"img_0001", "img_0004"}  # nothing else is in memory
    assert load_embedding_subset(tmp_path, "fake:model", set()).image_ids == []
    assert cached_image_ids(tmp_path, "fake:model") == ids  # the list of ids, no vector loaded
