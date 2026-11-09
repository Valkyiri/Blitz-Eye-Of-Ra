"""Validation findings and domain errors shared by every domain service."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One finding from a validator. ``code`` is stable and documented; ``location`` points at the input."""

    code: str
    message: str
    severity: Severity = Severity.ERROR
    location: str | None = None

    @property
    def is_error(self) -> bool:
        return self.severity is Severity.ERROR

    def render(self) -> str:
        where = f" @ {self.location}" if self.location else ""
        return f"[{self.severity.value}] {self.code}{where}: {self.message}"


class DomainError(ValueError):
    """Raised when a domain object would violate one of its invariants."""
