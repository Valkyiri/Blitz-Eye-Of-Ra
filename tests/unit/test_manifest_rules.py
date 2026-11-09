"""Registry-aware manifest rules with SYNTHETIC records against the real registry.

Each negative case asserts its issue code.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import pytest

from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.manifest_rules import LocatedRecord, check_records
from eye_of_ra.domain.records import ManifestRecord
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from tests import synthetic

TABLE = LicenseTable()


def run(registry: LandmarkRegistry, records: Iterable[Mapping[str, Any]]) -> list[str]:
    located = [
        LocatedRecord(f"line {index}", ManifestRecord.from_mapping(record))
        for index, record in enumerate(records, 1)
    ]
    return sorted(issue.code for issue in check_records(located, registry, TABLE))


def pair(**overrides: Any) -> list[dict[str, Any]]:
    """A consistent candidate + admitted pair for the default synthetic item."""
    record = synthetic.admitted(**overrides)
    return [synthetic.candidate_for(record), record]


def test_consistent_pair_passes(registry: LandmarkRegistry) -> None:
    assert run(registry, pair()) == []


def test_near_distractor_with_registry_category_passes(registry: LandmarkRegistry) -> None:
    distractor = synthetic.near_distractor()
    assert run(registry, [synthetic.candidate_for(distractor), distractor]) == []


def test_candidate_id_must_derive_from_source_and_item(registry: LandmarkRegistry) -> None:
    assert run(registry, [synthetic.candidate(candidate_id="cand_0000000000000000")]) == ["MAN-CANDIDATE-ID"]


def test_image_id_must_match_sha256_prefix(registry: LandmarkRegistry) -> None:
    assert run(registry, pair(image_id="img_0000000000000000")) == ["MAN-IMAGE-ID"]


def test_hand_set_license_class_is_rejected(registry: LandmarkRegistry) -> None:
    forged = synthetic.candidate(license_raw="CC BY-NC 2.0")
    forged.update({"license_class": "permissive", "license": "CC-BY-2.0"})
    found = run(registry, [forged])
    assert "MAN-LICENSE-CLASS" in found
    assert "MAN-LICENSE-ID" in found


def test_unknown_license_cannot_be_relabelled_admissible(registry: LandmarkRegistry) -> None:
    forged = synthetic.candidate(license_raw="Copyrighted free use")
    forged.update({"license_class": "permissive", "license": "CC-BY-4.0"})
    assert "MAN-LICENSE-CLASS" in run(registry, [forged])


@pytest.mark.parametrize(
    ("license_raw", "hand_set_class", "hand_set_license"),
    [
        ("Not public domain", "public_domain", "PDM-1.0"),
        ("Copyrighted, not public domain", "public_domain", "PDM-1.0"),
        ("Not CC0; all rights reserved", "public_domain", "CC0-1.0"),
        ("CC BY 4.0 - restrictions apply", "permissive", "CC-BY-4.0"),
    ],
)
def test_review_regressions_hand_set_classes_on_negated_strings_are_rejected(
    registry: LandmarkRegistry, license_raw: str, hand_set_class: str, hand_set_license: str
) -> None:
    forged = synthetic.candidate(license_raw=license_raw)
    forged.update({"license_class": hand_set_class, "license": hand_set_license})
    if hand_set_class == "permissive":
        forged.update(
            {
                "attribution_text": "Synthetic Author, forged attribution",
                "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "obligations": ["attribution", "link_license", "indicate_changes"],
            }
        )
    found = run(registry, [forged])
    assert "MAN-LICENSE-CLASS" in found
    assert "MAN-LICENSE-ID" in found


def test_missing_table_obligations_are_reported(registry: LandmarkRegistry) -> None:
    assert run(registry, [synthetic.candidate(obligations=["attribution", "share_alike"])]) == [
        "MAN-OBLIGATIONS"
    ]


def test_reserve_landmark_cannot_be_a_primary_label(registry: LandmarkRegistry) -> None:
    records = pair(landmark_id="lm_red_pyramid", site_id="site_dahshur", region_id="reg_cairo_south")
    assert run(registry, records) == ["MAN-LANDMARK-RESERVE"]


def test_unknown_landmark_is_reported(registry: LandmarkRegistry) -> None:
    assert run(registry, pair(landmark_id="lm_atlantis")) == ["MAN-LANDMARK-UNKNOWN"]


def test_site_and_region_must_match_registry(registry: LandmarkRegistry) -> None:
    assert run(registry, pair(site_id="site_kom_ombo")) == ["MAN-SITE-MISMATCH"]
    assert run(registry, pair(region_id="reg_giza")) == ["MAN-REGION-MISMATCH"]


def test_ambiguous_record_needs_a_known_site_and_consistent_region(registry: LandmarkRegistry) -> None:
    ambiguous = synthetic.admitted(split="test")
    ambiguous.update(
        {
            "label_status": "ambiguous",
            "landmark_id": None,
            "site_id": "site_giza_necropolis",
            "region_id": "reg_giza",
        }
    )
    ambiguous.pop("label_confidence")
    assert run(registry, [synthetic.candidate_for(ambiguous), ambiguous]) == []
    ambiguous["site_id"] = "site_nowhere"
    assert run(registry, [synthetic.candidate_for(ambiguous), ambiguous]) == ["MAN-SITE-UNKNOWN"]
    ambiguous.update({"site_id": "site_giza_necropolis", "region_id": "reg_alexandria"})
    assert run(registry, [synthetic.candidate_for(ambiguous), ambiguous]) == ["MAN-REGION-MISMATCH"]


def test_near_distractor_category_must_be_registered(registry: LandmarkRegistry) -> None:
    distractor = synthetic.near_distractor(distractor_category="Category:Food")
    assert run(registry, [synthetic.candidate_for(distractor), distractor]) == ["MAN-DISTRACTOR-CATEGORY"]


def test_reserve_identity_category_is_allowed_as_near_distractor(registry: LandmarkRegistry) -> None:
    distractor = synthetic.near_distractor(distractor_category="Category:Red Pyramid")
    assert run(registry, [synthetic.candidate_for(distractor), distractor]) == []


def test_admitted_record_needs_its_candidate(registry: LandmarkRegistry) -> None:
    assert run(registry, [synthetic.admitted()]) == ["MAN-CANDIDATE-MISSING"]


def test_admitted_record_must_agree_with_its_candidate(registry: LandmarkRegistry) -> None:
    record = synthetic.admitted()
    twin = synthetic.candidate_for(record)
    twin["license_raw"] = "CC BY-SA 3.0"
    twin.update(synthetic.license_fields("CC BY-SA 3.0"))
    assert run(registry, [twin, record]) == ["MAN-CANDIDATE-MISMATCH"]


def test_excluded_candidate_cannot_be_admitted(registry: LandmarkRegistry) -> None:
    record = synthetic.admitted()
    twin = synthetic.candidate_for(record)
    twin.update({"label_status": "excluded", "exclusion_reason": "not_photograph"})
    assert run(registry, [twin, record]) == ["MAN-CANDIDATE-EXCLUDED"]


def test_duplicates_are_reported(registry: LandmarkRegistry) -> None:
    record = synthetic.admitted()
    twin = synthetic.candidate_for(record)
    other = synthetic.admitted(item="File:SYNTHETIC_other.jpg")  # same seed -> same sha256 and image_id
    assert run(registry, [twin, twin, record, synthetic.candidate_for(other), other]) == [
        "MAN-DUP-CANDIDATE",
        "MAN-DUP-IMAGE-ID",
        "MAN-DUP-SHA256",
    ]


def test_source_group_and_session_may_not_straddle_splits(registry: LandmarkRegistry) -> None:
    gallery = synthetic.admitted(seed="g", split="gallery")
    test = synthetic.admitted(item="File:SYNTHETIC_second.jpg", seed="t", split="test")
    found = run(registry, [synthetic.candidate_for(gallery), gallery, synthetic.candidate_for(test), test])
    assert found == ["MAN-GROUP-LEAK", "MAN-SESSION-LEAK"]


def test_unassigned_records_never_count_as_leaks(registry: LandmarkRegistry) -> None:
    gallery = synthetic.admitted(seed="g", split="gallery")
    parked = synthetic.admitted(item="File:SYNTHETIC_second.jpg", seed="t", split="unassigned")
    assert (
        run(registry, [synthetic.candidate_for(gallery), gallery, synthetic.candidate_for(parked), parked])
        == []
    )


def test_mixed_dataset_versions_only_warn(registry: LandmarkRegistry) -> None:
    newer = synthetic.candidate(item="File:SYNTHETIC_v2.jpg", dataset_version="0.2.0")
    located = [
        LocatedRecord("line 1", ManifestRecord.from_mapping(synthetic.candidate())),
        LocatedRecord("line 2", ManifestRecord.from_mapping(newer)),
    ]
    issues = check_records(located, registry, TABLE)
    assert [issue.code for issue in issues] == ["MAN-MIXED-VERSIONS"]
    assert not issues[0].is_error
