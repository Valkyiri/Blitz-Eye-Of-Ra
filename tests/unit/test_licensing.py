"""License table (DATASET_PROTOCOL.md §2.1): exact-match rows, dual-license rule, and fail-closed behaviour.

Includes the regression cases from the Gate 1 independent review (negated or qualified strings that a
substring-based classifier accepted).
"""

from __future__ import annotations

import pytest

from eye_of_ra.domain.licensing import LicenseClass, LicenseTable, Obligation

TABLE = LicenseTable()
ATTR = Obligation.ATTRIBUTION
LINK = Obligation.LINK_LICENSE
CHANGES = Obligation.INDICATE_CHANGES
SA = Obligation.SHARE_ALIKE


@pytest.mark.parametrize(
    ("raw", "license_class", "license_id", "obligations"),
    [
        ("CC BY-SA 4.0", LicenseClass.RECIPROCAL, "CC-BY-SA-4.0", {ATTR, LINK, CHANGES, SA}),
        ("CC BY-SA 3.0", LicenseClass.RECIPROCAL, "CC-BY-SA-3.0", {ATTR, LINK, SA}),
        ("cc-by-sa-2.5", LicenseClass.RECIPROCAL, "CC-BY-SA-2.5", {ATTR, LINK, SA}),
        ("CC BY-SA 3.0 de", LicenseClass.RECIPROCAL, "CC-BY-SA-3.0", {ATTR, LINK, SA}),
        ("CC BY 4.0", LicenseClass.PERMISSIVE, "CC-BY-4.0", {ATTR, LINK, CHANGES}),
        ("CC BY 2.0", LicenseClass.PERMISSIVE, "CC-BY-2.0", {ATTR, LINK}),
        ("CC BY 2.0 fr", LicenseClass.PERMISSIVE, "CC-BY-2.0", {ATTR, LINK}),
        ("CC-BY-1.0", LicenseClass.PERMISSIVE, "CC-BY-1.0", {ATTR, LINK}),
        ("CC0", LicenseClass.PUBLIC_DOMAIN, "CC0-1.0", set()),
        ("CC0 1.0", LicenseClass.PUBLIC_DOMAIN, "CC0-1.0", set()),
        ("CC0 1.0 Universal", LicenseClass.PUBLIC_DOMAIN, "CC0-1.0", set()),
        ("Public domain", LicenseClass.PUBLIC_DOMAIN, "PDM-1.0", set()),
        ("Public Domain Mark 1.0", LicenseClass.PUBLIC_DOMAIN, "PDM-1.0", set()),
        ("PD-US", LicenseClass.PUBLIC_DOMAIN, "PDM-1.0", set()),
        ("PDM-owner", LicenseClass.PUBLIC_DOMAIN, "PDM-1.0", set()),
        ("No known copyright restrictions", LicenseClass.PUBLIC_DOMAIN, "PDM-1.0", set()),
        ("GFDL", LicenseClass.EXCLUDED_GFDL_ONLY, "GFDL-1.2", set()),
        ("GFDL 1.2", LicenseClass.EXCLUDED_GFDL_ONLY, "GFDL-1.2", set()),
        ("GFDL-1.3", LicenseClass.EXCLUDED_GFDL_ONLY, "GFDL-1.3", set()),
    ],
)
def test_documented_terms_classify_exactly(
    raw: str, license_class: LicenseClass, license_id: str, obligations: set[Obligation]
) -> None:
    decision = TABLE.classify(raw)
    assert decision.license_class is license_class
    assert decision.license == license_id
    assert decision.obligations == frozenset(obligations)


@pytest.mark.parametrize(
    "raw",
    ["CC BY-NC-SA 2.0", "CC BY-NC 4.0", "CC BY-ND 4.0", "CC BY-NC-ND 3.0", "cc-by-nc-2.0"],
)
def test_non_commercial_and_no_derivatives_terms_are_excluded(raw: str) -> None:
    decision = TABLE.classify(raw)
    assert decision.license_class is LicenseClass.EXCLUDED_NC_ND
    assert decision.license is None
    assert not decision.admissible


@pytest.mark.parametrize(
    "raw",
    [
        # Gate 1 independent review regressions: a substring classifier accepted all four.
        "Not public domain",
        "Copyrighted, not public domain",
        "Not CC0; all rights reserved",
        "CC BY 4.0 - restrictions apply",
        # Further negated, qualified or contradictory forms.
        "CC BY 4.0 (restrictions apply)",
        "Formerly CC BY-SA 3.0",
        "CC BY-SA 3.0 except the logo",
        "Public domain in the US only",
        "Public domain; also CC BY-SA 3.0",
        "CC BY-SA 4.0 and NoDerivs",
        "Creative Commons Attribution Non-Commercial",
        "All rights reserved",
    ],
)
def test_negated_qualified_or_contradictory_strings_fail_closed(raw: str) -> None:
    decision = TABLE.classify(raw)
    assert decision.license_class is LicenseClass.UNKNOWN, raw
    assert decision.license is None
    assert decision.obligations == frozenset()
    assert not decision.admissible


@pytest.mark.parametrize(
    "raw",
    [
        "Attribution",
        "Copyrighted free use",
        "FAL",
        "",
        "   ",
        "UNREADABLE",
        "unreadable",
        "CC BY 5.0",
        "CC BY-SA",
        "CC BY-SA-NC 2.0 something",
        "CC BY-SA-SA 4.0",
        "MIT",
        "Public domain / unknown",
        "/",
        " , ; ",
    ],
)
def test_unrecognised_strings_fail_closed_as_unknown(raw: str) -> None:
    decision = TABLE.classify(raw)
    assert decision.license_class is LicenseClass.UNKNOWN
    assert decision.license is None
    assert not decision.admissible


def test_dual_license_takes_most_permissive_admissible_option_when_every_part_is_recognised() -> None:
    assert TABLE.classify("GFDL / CC BY-SA 3.0").license == "CC-BY-SA-3.0"
    assert TABLE.classify("CC BY-SA 3.0 or CC BY 2.5").license == "CC-BY-2.5"
    assert TABLE.classify("CC BY-SA 4.0, CC BY-SA 3.0").license == "CC-BY-SA-4.0"
    assert TABLE.classify("CC0 & CC BY 4.0").license == "CC0-1.0"
    assert TABLE.classify("GFDL 1.2 | GFDL 1.3").license_class is LicenseClass.EXCLUDED_GFDL_ONLY


def test_dual_license_with_a_non_commercial_part_is_excluded() -> None:
    assert TABLE.classify("GFDL / CC BY-NC-SA 3.0").license_class is LicenseClass.EXCLUDED_NC_ND


def test_dual_license_with_an_unrecognised_part_is_unknown() -> None:
    assert TABLE.classify("CC BY-SA 3.0 / something else").license_class is LicenseClass.UNKNOWN
    assert TABLE.classify("CC BY 4.0 and see talk page").license_class is LicenseClass.UNKNOWN


def test_admissibility_matches_policy() -> None:
    admissible = {LicenseClass.PUBLIC_DOMAIN, LicenseClass.PERMISSIVE, LicenseClass.RECIPROCAL}
    for license_class in LicenseClass:
        assert license_class.admissible is (license_class in admissible)


def test_whitespace_and_case_are_normalised_before_exact_matching() -> None:
    assert TABLE.classify("  CC   BY-SA\t4.0 ").license == "CC-BY-SA-4.0"
    assert TABLE.classify("PUBLIC DOMAIN").license == "PDM-1.0"
