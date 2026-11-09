"""Load ``data/landmarks.json`` into the domain registry.

Structural validation uses pydantic models that forbid unknown fields, so drift between the file and the code
is caught at load time. Semantic invariants are checked by ``LandmarkRegistry.validate``.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from eye_of_ra.domain.taxonomy import (
    AvailabilityTier,
    CommonsEvidence,
    ConfusableGroup,
    Landmark,
    LandmarkRegistry,
    LicenseSample,
    Region,
    SelectionStatus,
    SelectionSummary,
    Site,
    ValidationStatus,
)


class RegistryLoadError(ValueError):
    """The registry file is missing, unreadable, or structurally invalid."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _RegionModel(_Strict):
    id: str
    name_en: str
    name_ar: str


class _SiteModel(_Strict):
    id: str
    region_id: str
    name_en: str
    name_ar: str
    identity_count: int = Field(ge=0)
    site_level_metrics: bool


class _LicenseSampleModel(_Strict):
    n: int = Field(ge=0)
    public_domain: int = Field(ge=0)
    permissive: int = Field(ge=0)
    reciprocal: int = Field(ge=0)
    excluded: int = Field(ge=0)
    unknown: int = Field(ge=0)
    distinct_authors: int = Field(ge=0)


class _CommonsModel(_Strict):
    category: str
    resolution: str
    files_top: int = Field(ge=0)
    subcats: int = Field(ge=0)
    files_depth1: int = Field(ge=0)
    raw_total: int = Field(ge=0)
    tier: AvailabilityTier
    license_sample: _LicenseSampleModel
    note: str | None = None


class _DistinctivenessModel(_Strict):
    level: str
    note: str


class _SelectionModel(_Strict):
    status: SelectionStatus
    rationale: str


class _ValidationModel(_Strict):
    status: ValidationStatus
    gate: str


class _LandmarkModel(_Strict):
    id: str
    site_id: str
    region_id: str
    name_en: str
    name_ar: str
    aliases_en: list[str]
    kind: str
    era: str
    confusable_group: str | None
    commons: _CommonsModel
    distinctiveness: _DistinctivenessModel
    selection: _SelectionModel
    validation: _ValidationModel


class _GroupModel(_Strict):
    id: str
    members: list[str]
    near_ood_commons_categories: list[str]
    note: str


class _SummaryModel(_Strict):
    candidates: int = Field(ge=0)
    shortlisted: int = Field(ge=0)
    shortlisted_at_risk: int = Field(ge=0)
    reserve: int = Field(ge=0)
    validated: int = Field(ge=0)


class _TiersModel(_Strict):
    metric: str
    A: str
    B: str
    C: str
    estimate_note: str


class _RegistryModel(_Strict):
    registry_version: str
    status: str
    status_note: str
    generated: str
    evidence: str
    taxonomy_rule: str
    availability_tiers: _TiersModel
    selection_summary: _SummaryModel
    regions: list[_RegionModel]
    sites: list[_SiteModel]
    confusable_groups: list[_GroupModel]
    landmarks: list[_LandmarkModel]


def load_registry(path: Path) -> LandmarkRegistry:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RegistryLoadError(f"cannot read registry {path}: {exc}") from exc
    try:
        model = _RegistryModel.model_validate_json(text)
    except ValidationError as exc:
        raise RegistryLoadError(
            f"registry {path} has {exc.error_count()} structural error(s):\n{exc}"
        ) from exc
    return _to_domain(model)


def _to_domain(model: _RegistryModel) -> LandmarkRegistry:
    return LandmarkRegistry(
        registry_version=model.registry_version,
        status=model.status,
        generated=model.generated,
        regions=tuple(Region(region.id, region.name_en, region.name_ar) for region in model.regions),
        sites=tuple(
            Site(
                site.id,
                site.region_id,
                site.name_en,
                site.name_ar,
                site.identity_count,
                site.site_level_metrics,
            )
            for site in model.sites
        ),
        confusable_groups=tuple(
            ConfusableGroup(
                group.id, tuple(group.members), tuple(group.near_ood_commons_categories), group.note
            )
            for group in model.confusable_groups
        ),
        landmarks=tuple(_landmark(landmark) for landmark in model.landmarks),
        selection_summary=SelectionSummary(
            candidates=model.selection_summary.candidates,
            shortlisted=model.selection_summary.shortlisted,
            shortlisted_at_risk=model.selection_summary.shortlisted_at_risk,
            reserve=model.selection_summary.reserve,
            validated=model.selection_summary.validated,
        ),
    )


def _landmark(model: _LandmarkModel) -> Landmark:
    sample = model.commons.license_sample
    return Landmark(
        id=model.id,
        site_id=model.site_id,
        region_id=model.region_id,
        name_en=model.name_en,
        name_ar=model.name_ar,
        aliases_en=tuple(model.aliases_en),
        kind=model.kind,
        era=model.era,
        confusable_group_id=model.confusable_group,
        commons=CommonsEvidence(
            category=model.commons.category,
            resolution=model.commons.resolution,
            files_top=model.commons.files_top,
            subcats=model.commons.subcats,
            files_depth1=model.commons.files_depth1,
            raw_total=model.commons.raw_total,
            tier=model.commons.tier,
            license_sample=LicenseSample(
                n=sample.n,
                public_domain=sample.public_domain,
                permissive=sample.permissive,
                reciprocal=sample.reciprocal,
                excluded=sample.excluded,
                unknown=sample.unknown,
                distinct_authors=sample.distinct_authors,
            ),
            note=model.commons.note,
        ),
        distinctiveness_level=model.distinctiveness.level,
        distinctiveness_note=model.distinctiveness.note,
        selection_status=model.selection.status,
        selection_rationale=model.selection.rationale,
        validation_status=model.validation.status,
        validation_gate=model.validation.gate,
    )
