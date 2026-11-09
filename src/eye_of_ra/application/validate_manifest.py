"""Use case: two-layer manifest validation (schema, then registry-aware rules). Fails closed.

The use case receives already-read lines and a schema-check callable, so it has no file or library dependency
and can be exercised without disk access. Adapters supply both in the composition root.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from eye_of_ra.domain.errors import DomainError, Severity, ValidationIssue
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.manifest_rules import LocatedRecord, check_records
from eye_of_ra.domain.records import ManifestLine, ManifestRecord
from eye_of_ra.domain.taxonomy import LandmarkRegistry

SchemaCheck = Callable[[Mapping[str, Any]], Sequence[str]]


@dataclass(frozen=True)
class ManifestReport:
    lines_total: int
    lines_parsed: int
    schema_valid: int
    records_checked: int
    stage_counts: Mapping[str, int]
    label_counts: Mapping[str, int]
    split_counts: Mapping[str, int]
    license_table_version: str
    issues: tuple[ValidationIssue, ...]

    @property
    def error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.is_error)

    @property
    def warning_count(self) -> int:
        return sum(1 for issue in self.issues if not issue.is_error)

    @property
    def ok(self) -> bool:
        return self.error_count == 0

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "lines_total": self.lines_total,
            "lines_parsed": self.lines_parsed,
            "schema_valid": self.schema_valid,
            "records_checked": self.records_checked,
            "stage_counts": dict(self.stage_counts),
            "label_counts": dict(self.label_counts),
            "split_counts": dict(self.split_counts),
            "license_table_version": self.license_table_version,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "issues": [issue.render() for issue in self.issues],
        }


def validate_manifest(
    lines: Iterable[ManifestLine],
    registry: LandmarkRegistry,
    schema_check: SchemaCheck,
    license_table: LicenseTable | None = None,
) -> ManifestReport:
    table = license_table or LicenseTable()
    all_lines = list(lines)
    issues: list[ValidationIssue] = []
    located: list[LocatedRecord] = []
    parsed = 0
    schema_valid = 0
    for line in all_lines:
        location = f"line {line.line_no}"
        if line.data is None:
            issues.append(ValidationIssue("MAN-JSON", line.error or "unreadable line", location=location))
            continue
        parsed += 1
        violations = schema_check(line.data)
        if violations:
            issues.extend(
                ValidationIssue("MAN-SCHEMA", violation, location=location) for violation in violations
            )
            continue
        schema_valid += 1
        try:
            record = ManifestRecord.from_mapping(line.data)
        except DomainError as exc:
            issues.append(ValidationIssue("MAN-RECORD", str(exc), location=location))
            continue
        located.append(LocatedRecord(location, record))
    if not all_lines:
        issues.append(ValidationIssue("MAN-EMPTY", "manifest contains no records", severity=Severity.WARNING))
    issues.extend(check_records(located, registry, table))
    records = [item.record for item in located]
    return ManifestReport(
        lines_total=len(all_lines),
        lines_parsed=parsed,
        schema_valid=schema_valid,
        records_checked=len(records),
        stage_counts=dict(Counter(record.record_stage.value for record in records)),
        label_counts=dict(Counter(record.label_status.value for record in records)),
        split_counts=dict(Counter(record.split.value for record in records)),
        license_table_version=table.VERSION,
        issues=tuple(issues),
    )
