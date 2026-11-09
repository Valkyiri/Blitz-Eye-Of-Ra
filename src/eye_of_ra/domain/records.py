"""Dataset manifest records (data/manifest.schema.json) as typed domain values.

``ManifestRecord.from_mapping`` expects a record that already passed the schema layer; it only converts types
and raises ``DomainError`` when a value is outside the enumerations. The registry-aware checks live in
``manifest_rules``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, StrEnum
from typing import Any, Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.licensing import LicenseClass, Obligation

ID_HEX_LENGTH: Final = 16


class RecordStage(StrEnum):
    CANDIDATE = "candidate"
    ADMITTED = "admitted"


class LabelStatus(StrEnum):
    UNLABELLED = "unlabelled"
    PRIMARY = "primary"
    AMBIGUOUS = "ambiguous"
    DISTRACTOR_NEAR = "distractor_near"
    DISTRACTOR_FAR = "distractor_far"
    EXCLUDED = "excluded"

    @property
    def is_distractor(self) -> bool:
        return self in {LabelStatus.DISTRACTOR_NEAR, LabelStatus.DISTRACTOR_FAR}


class Split(StrEnum):
    GALLERY = "gallery"
    VAL = "val"
    CALIB = "calib"
    TEST = "test"
    HOLDOUT = "holdout"
    """Frozen evaluation images reserved for a later gate; never used for selection, calibration or
    Milestone 5 reporting (DATASET_PROTOCOL.md §4)."""
    UNASSIGNED = "unassigned"


class ViewType(StrEnum):
    EXTERIOR_WIDE = "exterior_wide"
    FACADE = "facade"
    INTERIOR = "interior"
    DETAIL = "detail"
    AERIAL = "aerial"
    NIGHT = "night"
    UNKNOWN = "unknown"


class Condition(StrEnum):
    CROWD = "crowd"
    OCCLUSION = "occlusion"
    PARTIAL = "partial"
    LOW_LIGHT = "low_light"
    WEATHER = "weather"
    SELFIE = "selfie"
    SCAFFOLDING = "scaffolding"
    WATERMARK = "watermark"
    VEHICLE = "vehicle"


class Source(StrEnum):
    WIKIMEDIA_COMMONS = "wikimedia_commons"
    FLICKR = "flickr"
    GLDV2_INDEX = "gldv2_index"
    SELF_COLLECTED = "self_collected"
    OTHER = "other"


class ExclusionReason(StrEnum):
    NOT_PHOTOGRAPH = "not_photograph"
    ARTIFACT_CLOSEUP = "artifact_closeup"
    HISTORIC_PRE_1950 = "historic_pre_1950"
    DERIVATIVE_WORK = "derivative_work"
    LOW_RESOLUTION = "low_resolution"
    DUPLICATE = "duplicate"
    LICENSE_UNVERIFIED = "license_unverified"
    LICENSE_EXCLUDED = "license_excluded"
    PROMINENT_FACES = "prominent_faces"
    OUT_OF_SCOPE = "out_of_scope"


class LabelConfidence(StrEnum):
    CERTAIN = "certain"
    PROBABLE = "probable"


class ReviewStatus(StrEnum):
    UNREVIEWED = "unreviewed"
    REVIEWED = "reviewed"
    DISPUTED = "disputed"


def candidate_id_for(source: Source, source_item_id: str) -> str:
    """``cand_`` + first 16 hex characters of SHA-256 over ``"<source>:<source_item_id>"``."""
    digest = hashlib.sha256(f"{source.value}:{source_item_id}".encode()).hexdigest()
    return f"cand_{digest[:ID_HEX_LENGTH]}"


def image_id_for(sha256_hex: str) -> str:
    """``img_`` + first 16 hex characters of the file's SHA-256."""
    return f"img_{sha256_hex[:ID_HEX_LENGTH]}"


@dataclass(frozen=True, slots=True)
class ManifestLine:
    """A raw manifest line before validation; ``data`` is None when the line could not be parsed."""

    line_no: int
    data: Mapping[str, Any] | None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ManifestRecord:
    candidate_id: str
    record_stage: RecordStage
    dataset_version: str
    label_status: LabelStatus
    source: Source
    source_item_id: str
    source_url: str
    source_group_id: str
    license_raw: str
    license_class: LicenseClass
    obligations: frozenset[Obligation]
    split: Split
    review_status: ReviewStatus
    image_id: str | None = None
    landmark_id: str | None = None
    site_id: str | None = None
    region_id: str | None = None
    distractor_category: str | None = None
    view_type: ViewType | None = None
    conditions: frozenset[Condition] = frozenset()
    session_id: str | None = None
    author: str | None = None
    license: str | None = None
    license_review_ref: str | None = None
    attribution_text: str | None = None
    sha256: str | None = None
    phash: str | None = None
    width: int | None = None
    height: int | None = None
    mime: str | None = None
    split_version: str | None = None
    exclusion_reason: ExclusionReason | None = None
    label_confidence: LabelConfidence | None = None

    @property
    def is_admitted(self) -> bool:
        return self.record_stage is RecordStage.ADMITTED

    @property
    def is_candidate(self) -> bool:
        return self.record_stage is RecordStage.CANDIDATE

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> ManifestRecord:
        try:
            return cls(
                candidate_id=_text(data, "candidate_id"),
                record_stage=RecordStage(data["record_stage"]),
                dataset_version=_text(data, "dataset_version"),
                label_status=LabelStatus(data["label_status"]),
                source=Source(data["source"]),
                source_item_id=_text(data, "source_item_id"),
                source_url=_text(data, "source_url"),
                source_group_id=_text(data, "source_group_id"),
                license_raw=_text(data, "license_raw"),
                license_class=LicenseClass(data["license_class"]),
                obligations=frozenset(Obligation(value) for value in data.get("obligations", [])),
                split=Split(data["split"]),
                review_status=ReviewStatus(data["review_status"]),
                image_id=_optional_text(data, "image_id"),
                landmark_id=_optional_text(data, "landmark_id"),
                site_id=_optional_text(data, "site_id"),
                region_id=_optional_text(data, "region_id"),
                distractor_category=_optional_text(data, "distractor_category"),
                view_type=_optional_enum(ViewType, data, "view_type"),
                conditions=frozenset(Condition(value) for value in data.get("conditions", [])),
                session_id=_optional_text(data, "session_id"),
                author=_optional_text(data, "author"),
                license=_optional_text(data, "license"),
                license_review_ref=_optional_text(data, "license_review_ref"),
                attribution_text=_optional_text(data, "attribution_text"),
                sha256=_optional_text(data, "sha256"),
                phash=_optional_text(data, "phash"),
                width=_optional_int(data, "width"),
                height=_optional_int(data, "height"),
                mime=_optional_text(data, "mime"),
                split_version=_optional_text(data, "split_version"),
                exclusion_reason=_optional_enum(ExclusionReason, data, "exclusion_reason"),
                label_confidence=_optional_enum(LabelConfidence, data, "label_confidence"),
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise DomainError(f"manifest record is not well-formed: {exc}") from exc


def _text(data: Mapping[str, Any], key: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise TypeError(f"{key} must be a string")
    return value


def _optional_text(data: Mapping[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f"{key} must be a string or null")
    return value


def _optional_int(data: Mapping[str, Any], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{key} must be an integer or null")
    return value


def _optional_enum[E: Enum](enum_type: type[E], data: Mapping[str, Any], key: str) -> E | None:
    value = data.get(key)
    if value is None:
        return None
    return enum_type(value)
