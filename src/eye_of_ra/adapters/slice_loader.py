"""Load a slice specification JSON into the domain ``SliceSpec`` (unknown fields forbidden)."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from eye_of_ra.domain.records import LabelStatus
from eye_of_ra.domain.slice import AmbiguousSource, DistractorSource, SliceLandmark, SliceSpec


class SliceSpecError(ValueError):
    """The slice specification is missing or invalid."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _LandmarkModel(_Strict):
    landmark_id: str
    commons_categories: list[str] = Field(min_length=1)
    wikipedia_title: str
    rationale: str
    target: int | None = Field(default=None, gt=0)


class _DistractorModel(_Strict):
    category: str
    label_status: LabelStatus
    target: int = Field(gt=0)
    theme: str | None = None


class _AmbiguousModel(_Strict):
    category: str
    site_id: str
    target: int = Field(gt=0)


class _SpecModel(_Strict):
    slice_id: str
    dataset_version: str
    seed: int
    per_identity_target: int = Field(gt=0)
    landmarks: list[_LandmarkModel] = Field(min_length=1)
    distractors: list[_DistractorModel]
    ambiguous: list[_AmbiguousModel]
    title_exclusions: list[str]
    min_year: int
    min_side_px: int = Field(gt=0)


def load_slice_spec(path: Path) -> SliceSpec:
    try:
        model = _SpecModel.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SliceSpecError(f"cannot read slice spec {path}: {exc}") from exc
    except ValidationError as exc:
        raise SliceSpecError(f"slice spec {path} is invalid:\n{exc}") from exc
    return SliceSpec(
        slice_id=model.slice_id,
        dataset_version=model.dataset_version,
        seed=model.seed,
        per_identity_target=model.per_identity_target,
        landmarks=tuple(
            SliceLandmark(
                item.landmark_id,
                tuple(item.commons_categories),
                item.wikipedia_title,
                item.rationale,
                item.target,
            )
            for item in model.landmarks
        ),
        distractors=tuple(
            DistractorSource(item.category, item.label_status, item.target, item.theme)
            for item in model.distractors
        ),
        ambiguous=tuple(
            AmbiguousSource(item.category, item.site_id, item.target) for item in model.ambiguous
        ),
        title_exclusions=tuple(model.title_exclusions),
        min_year=model.min_year,
        min_side_px=model.min_side_px,
    )
