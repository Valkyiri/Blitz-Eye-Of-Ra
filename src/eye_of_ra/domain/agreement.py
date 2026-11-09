"""Inter-labeller agreement for the human label audit (DATASET_PROTOCOL.md §3.3): Cohen's κ and the list of
disagreements that go to conflict resolution. Standard library only."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

KAPPA_LANDMARK_MIN = 0.80
KAPPA_LABEL_STATUS_MIN = 0.75


def cohen_kappa(first: Sequence[str], second: Sequence[str]) -> float | None:
    """Chance-corrected agreement between two labellers over the same items; ``None`` with no items.
    Perfect agreement on a single category returns 1.0 (chance agreement is then undefined)."""
    if len(first) != len(second):
        raise ValueError("both labellers must label the same items")
    if not first:
        return None
    n = len(first)
    observed = sum(1 for a, b in zip(first, second, strict=True) if a == b) / n
    counts_a, counts_b = Counter(first), Counter(second)
    expected = sum(counts_a[label] * counts_b[label] for label in set(first) | set(second)) / (n * n)
    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0
    return (observed - expected) / (1.0 - expected)


@dataclass
class AgreementReport:
    items: int = 0
    percent_agreement: dict[str, float | None] = field(default_factory=dict)
    kappa: dict[str, float | None] = field(default_factory=dict)
    thresholds: dict[str, float] = field(
        default_factory=lambda: {"landmark_id": KAPPA_LANDMARK_MIN, "label_status": KAPPA_LABEL_STATUS_MIN}
    )
    disagreements: list[dict[str, Any]] = field(default_factory=list)
    unanswered: list[str] = field(default_factory=list)

    @property
    def passes(self) -> bool | None:
        """``True`` when every κ meets its threshold, ``False`` when one misses, ``None`` when undefined."""
        values = [(self.kappa.get(field_name), minimum) for field_name, minimum in self.thresholds.items()]
        if any(value is None for value, _ in values):
            return None
        return all(value is not None and value >= minimum for value, minimum in values)

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": self.items,
            "percent_agreement": self.percent_agreement,
            "kappa": self.kappa,
            "thresholds": self.thresholds,
            "passes": self.passes,
            "disagreements": self.disagreements,
            "unanswered": self.unanswered,
        }


def agreement_report(
    key: Sequence[dict[str, Any]],
    answers: dict[str, dict[str, Any]],
    fields: Sequence[str] = ("landmark_id", "label_status"),
) -> AgreementReport:
    """``key`` rows carry ``image_id`` plus the first labeller's fields; ``answers`` maps image_id to the
    second labeller's fields. Items the second labeller left entirely blank are listed, not scored;
    a blank ``landmark_id`` on a non-primary answer is a legitimate value."""
    report = AgreementReport()
    paired = []
    for row in key:
        answer = answers.get(row["image_id"])
        if not answer or all(answer.get(field_name) in (None, "") for field_name in fields):
            report.unanswered.append(row["image_id"])
            continue
        paired.append((row, answer))
    report.items = len(paired)
    for field_name in fields:
        first = [str(row.get(field_name)) for row, _ in paired]
        second = [str(answer.get(field_name)) for _, answer in paired]
        report.kappa[field_name] = cohen_kappa(first, second)
        report.percent_agreement[field_name] = (
            sum(1 for a, b in zip(first, second, strict=True) if a == b) / len(paired) if paired else None
        )
    for row, answer in paired:
        differing = {
            field_name: {"first": row.get(field_name), "second": answer.get(field_name)}
            for field_name in fields
            if str(row.get(field_name)) != str(answer.get(field_name))
        }
        if differing:
            report.disagreements.append({"image_id": row["image_id"], **differing})
    return report
