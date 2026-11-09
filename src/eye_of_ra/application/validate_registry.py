"""Use case: validate the landmark registry and summarise it."""

from __future__ import annotations

from dataclasses import dataclass

from eye_of_ra.domain.errors import ValidationIssue
from eye_of_ra.domain.taxonomy import LandmarkRegistry


@dataclass(frozen=True)
class RegistryReport:
    registry_version: str
    status: str
    regions: int
    sites: int
    confusable_groups: int
    landmarks: int
    recognition_targets: int
    reserve: int
    issues: tuple[ValidationIssue, ...]

    @property
    def error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.is_error)

    @property
    def ok(self) -> bool:
        return self.error_count == 0

    def to_dict(self) -> dict[str, object]:
        return {
            "registry_version": self.registry_version,
            "status": self.status,
            "counts": {
                "regions": self.regions,
                "sites": self.sites,
                "confusable_groups": self.confusable_groups,
                "landmarks": self.landmarks,
                "recognition_targets": self.recognition_targets,
                "reserve": self.reserve,
            },
            "ok": self.ok,
            "error_count": self.error_count,
            "issues": [issue.render() for issue in self.issues],
        }


def validate_registry(registry: LandmarkRegistry) -> RegistryReport:
    return RegistryReport(
        registry_version=registry.registry_version,
        status=registry.status,
        regions=len(registry.regions),
        sites=len(registry.sites),
        confusable_groups=len(registry.confusable_groups),
        landmarks=len(registry.landmarks),
        recognition_targets=len(registry.recognition_targets),
        reserve=len(registry.reserve_landmarks),
        issues=tuple(registry.validate()),
    )
