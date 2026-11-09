"""Slice specification: identities, Commons categories, distractors and corpus pages of one dataset slice."""

from __future__ import annotations

from dataclasses import dataclass

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.records import LabelStatus


@dataclass(frozen=True, slots=True)
class SliceLandmark:
    landmark_id: str
    commons_categories: tuple[str, ...]
    wikipedia_title: str
    rationale: str
    target: int | None = None
    """Per-identity admitted-image target; falls back to ``SliceSpec.per_identity_target``."""


@dataclass(frozen=True, slots=True)
class DistractorSource:
    category: str
    label_status: LabelStatus
    target: int
    theme: str | None = None

    def __post_init__(self) -> None:
        if not self.label_status.is_distractor:
            raise DomainError("distractor sources must be distractor_near or distractor_far")


@dataclass(frozen=True, slots=True)
class AmbiguousSource:
    category: str
    site_id: str
    target: int


@dataclass(frozen=True, slots=True)
class SliceSpec:
    slice_id: str
    dataset_version: str
    seed: int
    per_identity_target: int
    landmarks: tuple[SliceLandmark, ...]
    distractors: tuple[DistractorSource, ...]
    ambiguous: tuple[AmbiguousSource, ...]
    title_exclusions: tuple[str, ...]
    min_year: int
    min_side_px: int

    @property
    def landmark_ids(self) -> tuple[str, ...]:
        return tuple(landmark.landmark_id for landmark in self.landmarks)

    @property
    def split_version(self) -> str:
        return f"splits-{self.slice_id}-seed{self.seed}"
