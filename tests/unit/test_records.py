"""Manifest record parsing and stable identifier derivation (SYNTHETIC records)."""

from __future__ import annotations

import pytest

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.licensing import LicenseClass, Obligation
from eye_of_ra.domain.records import (
    Condition,
    LabelStatus,
    ManifestRecord,
    RecordStage,
    Source,
    Split,
    candidate_id_for,
    image_id_for,
)
from tests import synthetic


def test_candidate_id_is_deterministic_and_source_scoped() -> None:
    first = candidate_id_for(Source.WIKIMEDIA_COMMONS, "File:X.jpg")
    assert first == candidate_id_for(Source.WIKIMEDIA_COMMONS, "File:X.jpg")
    assert first != candidate_id_for(Source.FLICKR, "File:X.jpg")
    assert first.startswith("cand_")
    assert len(first) == len("cand_") + 16


def test_image_id_is_the_sha256_prefix() -> None:
    sha = synthetic.synthetic_sha256("x")
    assert image_id_for(sha) == f"img_{sha[:16]}"


def test_admitted_record_round_trips_through_from_mapping() -> None:
    data = synthetic.admitted()
    record = ManifestRecord.from_mapping(data)
    assert record.is_admitted and not record.is_candidate
    assert record.record_stage is RecordStage.ADMITTED
    assert record.label_status is LabelStatus.PRIMARY
    assert record.split is Split.GALLERY
    assert record.license_class is LicenseClass.RECIPROCAL
    assert Obligation.SHARE_ALIKE in record.obligations
    assert record.conditions == frozenset({Condition.CROWD})
    assert record.width == 2048
    assert record.image_id == data["image_id"]


def test_candidate_record_has_no_image_fields() -> None:
    record = ManifestRecord.from_mapping(synthetic.candidate())
    assert record.is_candidate
    assert record.image_id is None
    assert record.sha256 is None
    assert record.label_status is LabelStatus.UNLABELLED
    assert record.label_status.is_distractor is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"record_stage": "finished"},
        {"label_status": "maybe"},
        {"license_class": "cc-by"},
        {"width": "wide"},
        {"width": True},
        {"candidate_id": 42},
        {"obligations": ["attribution", "pay_royalties"]},
        {"view_type": "panorama"},
    ],
)
def test_values_outside_the_enumerations_raise_domain_error(overrides: dict[str, object]) -> None:
    data = synthetic.admitted()
    data.update(overrides)
    with pytest.raises(DomainError):
        ManifestRecord.from_mapping(data)


def test_missing_required_key_raises_domain_error() -> None:
    data = synthetic.candidate()
    del data["source_group_id"]
    with pytest.raises(DomainError, match="source_group_id"):
        ManifestRecord.from_mapping(data)
