"""SYNTHETIC test fixtures. No real images exist behind these records: hashes are derived from test strings,
URLs point at non-existent files, and authors are invented. They reference real registry identifiers only so
that registry-aware checks can be exercised.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.records import ManifestLine, Source, candidate_id_for, image_id_for
from eye_of_ra.domain.split_access import PURPOSE_GATE3, FrozenSplitGrant

DATASET_VERSION = "0.1.0"
SPLIT_VERSION = "splits-test-seed1"
SYNTHETIC_ITEM = "File:SYNTHETIC_edfu_pylon.jpg"
SYNTHETIC_GROUP = "wikimedia_commons:synthetic author"
SYNTHETIC_SESSION = f"{SYNTHETIC_GROUP}:2024-03-01"
LICENSE_URLS = {
    "CC-BY-SA-4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC-BY-2.0": "https://creativecommons.org/licenses/by/2.0/",
}
_TABLE = LicenseTable()


def synthetic_grant(run_id: str = "synthetic-run") -> FrozenSplitGrant:
    """A grant for the test split of SYNTHETIC records only. Real grants come from the ledger adapter."""
    return FrozenSplitGrant(run_id, PURPOSE_GATE3, synthetic_sha256("preregistration"))


def synthetic_sha256(seed: str) -> str:
    """Deterministic fake file hash; there is no file."""
    return hashlib.sha256(f"synthetic-file:{seed}".encode()).hexdigest()


def license_fields(license_raw: str) -> dict[str, Any]:
    """License fields exactly as the production table derives them (keeps tests consistent with it)."""
    decision = _TABLE.classify(license_raw)
    fields: dict[str, Any] = {
        "license_raw": license_raw,
        "license": decision.license,
        "license_class": decision.license_class.value,
        "obligations": sorted(obligation.value for obligation in decision.obligations),
    }
    if decision.license_class.value in {"permissive", "reciprocal"}:
        fields["license_url"] = LICENSE_URLS.get(
            decision.license or "", "https://creativecommons.org/licenses/"
        )
        fields["attribution_text"] = f"Synthetic Author, {SYNTHETIC_ITEM}, Wikimedia Commons, {license_raw}"
    return fields


def candidate(
    *,
    source: Source = Source.WIKIMEDIA_COMMONS,
    item: str = SYNTHETIC_ITEM,
    license_raw: str = "CC BY-SA 4.0",
    **overrides: Any,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "candidate_id": candidate_id_for(source, item),
        "record_stage": "candidate",
        "dataset_version": DATASET_VERSION,
        "label_status": "unlabelled",
        "source": source.value,
        "source_item_id": item,
        "source_url": f"https://commons.wikimedia.org/wiki/{item}",
        "source_group_id": SYNTHETIC_GROUP,
        "session_id": SYNTHETIC_SESSION,
        "author": "Synthetic Author",
        **license_fields(license_raw),
        "split": "unassigned",
        "review_status": "unreviewed",
    }
    record.update(overrides)
    return record


def admitted(
    *,
    source: Source = Source.WIKIMEDIA_COMMONS,
    item: str = SYNTHETIC_ITEM,
    license_raw: str = "CC BY-SA 4.0",
    seed: str = "a",
    landmark_id: str = "lm_edfu_temple",
    site_id: str = "site_edfu",
    region_id: str = "reg_upper_egypt",
    split: str = "gallery",
    **overrides: Any,
) -> dict[str, Any]:
    sha = synthetic_sha256(seed)
    record = candidate(source=source, item=item, license_raw=license_raw)
    record.update(
        {
            "image_id": image_id_for(sha),
            "record_stage": "admitted",
            "label_status": "primary",
            "landmark_id": landmark_id,
            "site_id": site_id,
            "region_id": region_id,
            "view_type": "facade",
            "conditions": ["crowd"],
            "sha256": sha,
            "phash": sha[:16],
            "width": 2048,
            "height": 1365,
            "mime": "image/jpeg",
            "split": split,
            "split_version": SPLIT_VERSION,
            "label_confidence": "certain",
            "labeler": "synthetic-labeller",
            "labeled_at": "2026-12-01",
            "review_status": "reviewed",
        }
    )
    if record["license_class"] == "reciprocal":
        record["license_review_ref"] = "LR-TEST-001"
    record.update(overrides)
    return record


def near_distractor(
    *, item: str = "File:SYNTHETIC_rifai.jpg", seed: str = "d", split: str = "calib", **overrides: Any
) -> dict[str, Any]:
    record = admitted(item=item, license_raw="Public domain", seed=seed, split=split)
    for key in ("landmark_id", "site_id", "region_id", "label_confidence", "conditions"):
        record.pop(key, None)
    record.update(
        {
            "label_status": "distractor_near",
            "landmark_id": None,
            "distractor_category": "Category:Al-Rifa'i Mosque",
            "source_group_id": "wikimedia_commons:synthetic distractor author",
            "session_id": None,
        }
    )
    record.update(overrides)
    return record


def candidate_for(record: Mapping[str, Any]) -> dict[str, Any]:
    """The candidate-stage twin of an admitted record (same source, item and raw license)."""
    source = Source(record["source"])
    twin = candidate(
        source=source, item=str(record["source_item_id"]), license_raw=str(record["license_raw"])
    )
    twin["source_group_id"] = record["source_group_id"]
    twin["session_id"] = record.get("session_id")
    return twin


def lines(records: Iterable[Mapping[str, Any]]) -> list[ManifestLine]:
    return [ManifestLine(line_no, dict(record)) for line_no, record in enumerate(records, start=1)]


def write_jsonl(path: Path, records: Iterable[Mapping[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return path
