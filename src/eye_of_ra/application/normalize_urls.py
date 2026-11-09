"""Use case: make every URL field of an existing manifest an RFC 3986 URI without touching anything else.

Commons records get their ``source_url`` rebuilt from the stored title (``source_item_id`` is the identity and
``candidate_id`` is derived from it, so the rebuilt URL cannot drift); other sources and the remaining URL
fields are repaired with ``normalize_url``. Labels, splits, hashes, membership and ordering are untouched.
Deterministic and idempotent.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from eye_of_ra.domain.records import Source
from eye_of_ra.domain.sources import commons_file_page_url
from eye_of_ra.domain.urls import normalize_url

URL_FIELDS: tuple[str, ...] = ("source_url", "author_url", "license_url")


@dataclass
class UrlNormalizationReport:
    records: int = 0
    records_changed: int = 0
    fields_changed: Counter[str] = field(default_factory=Counter)

    def to_dict(self) -> dict[str, Any]:
        return {
            "records": self.records,
            "records_changed": self.records_changed,
            "fields_changed": dict(self.fields_changed),
        }


def normalized_source_url(record: dict[str, Any]) -> str:
    if record.get("source") == Source.WIKIMEDIA_COMMONS.value:
        return commons_file_page_url(str(record["source_item_id"]))
    return normalize_url(str(record["source_url"]))


def normalize_manifest_urls(
    records: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], UrlNormalizationReport]:
    report = UrlNormalizationReport(records=len(records))
    result: list[dict[str, Any]] = []
    for record in records:
        updated = dict(record)
        changed = False
        for key in URL_FIELDS:
            current = updated.get(key)
            if not current:
                continue
            new = normalized_source_url(updated) if key == "source_url" else normalize_url(str(current))
            if new != current:
                updated[key] = new
                report.fields_changed[key] += 1
                changed = True
        report.records_changed += int(changed)
        result.append(updated)
    return result, report
