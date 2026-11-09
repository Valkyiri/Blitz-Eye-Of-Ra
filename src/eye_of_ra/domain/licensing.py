"""License classification (data/DATASET_PROTOCOL.md §2.1).

Pure policy: a raw license string becomes a class, an SPDX-style identifier and a set of obligations.
Recognition is by exact, normalised match against documented Wikimedia Commons ``LicenseShortName`` values
and their SPDX-style spellings; nothing is inferred from substrings. Multi-part strings (dual licensing) are
accepted only when they use a documented separator and every part is itself recognised. Negated, qualified,
contradictory or otherwise unclear strings are ``UNKNOWN`` and therefore inadmissible: the table fails closed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar, Final


class LicenseClass(StrEnum):
    PUBLIC_DOMAIN = "public_domain"
    PERMISSIVE = "permissive"
    RECIPROCAL = "reciprocal"
    EXCLUDED_NC_ND = "excluded_nc_nd"
    EXCLUDED_GFDL_ONLY = "excluded_gfdl_only"
    EXCLUDED_OTHER = "excluded_other"
    UNKNOWN = "unknown"

    @property
    def admissible(self) -> bool:
        return self in ADMISSIBLE_CLASSES


ADMISSIBLE_CLASSES: Final = frozenset(
    {LicenseClass.PUBLIC_DOMAIN, LicenseClass.PERMISSIVE, LicenseClass.RECIPROCAL}
)


class Obligation(StrEnum):
    ATTRIBUTION = "attribution"
    SHARE_ALIKE = "share_alike"
    INDICATE_CHANGES = "indicate_changes"
    LINK_LICENSE = "link_license"


UNREADABLE: Final = "UNREADABLE"
PUBLIC_DOMAIN_LICENSES: Final = frozenset({"PDM-1.0", "CC0-1.0"})


@dataclass(frozen=True, slots=True)
class LicenseDecision:
    license_class: LicenseClass
    license: str | None
    obligations: frozenset[Obligation]

    @property
    def admissible(self) -> bool:
        return self.license_class.admissible


# Documented separators between the parts of a dual- or multi-licensed string. Anything else (" - ", "(",
# "except", "also", ...) is not a separator, so the whole string stays one unrecognised term.
_SEPARATORS = re.compile(r"\s*(?:/|,|;|&|\||\bor\b|\band\b)\s*")

# One Creative Commons term, anchored: "cc by[-nc][-nd][-sa] <version>[ <jurisdiction>]" with space or hyphen
# between tokens. The version must also be in _CC_VERSIONS.
_CC_TERM = re.compile(
    r"^cc[ -]by(?P<modifiers>(?:[ -](?:nc|nd|sa))*)[ -](?P<version>[0-9]\.[0-9])"
    r"(?: [a-z]{2}(?:-[a-z]{2})?)?$"
)
_CC_VERSIONS: Final = frozenset({"1.0", "2.0", "2.5", "3.0", "4.0"})
_INDICATE_CHANGES_FROM: Final = "4.0"

# Exact public-domain terms: Commons LicenseShortName values and PD/PDM template names used as raw strings.
_PUBLIC_DOMAIN_TERMS: Final = frozenset(
    {
        "public domain",
        "public domain mark",
        "public domain mark 1.0",
        "pdm-1.0",
        "pdm-owner",
        "pd-us",
        "pd-old",
        "pd-art",
        "pd-self",
        "pd-author",
        "no known copyright restrictions",
    }
)
_CC0_TERMS: Final = frozenset({"cc0", "cc0 1.0", "cc0-1.0", "cc0 1.0 universal"})
_GFDL_TERMS: Final = {
    "gfdl": "GFDL-1.2",
    "gfdl 1.2": "GFDL-1.2",
    "gfdl-1.2": "GFDL-1.2",
    "gfdl 1.3": "GFDL-1.3",
    "gfdl-1.3": "GFDL-1.3",
}
_CLASS_RANK: Final = {
    LicenseClass.PUBLIC_DOMAIN: 0,
    LicenseClass.PERMISSIVE: 1,
    LicenseClass.RECIPROCAL: 2,
}


class LicenseTable:
    """Versioned classification table. ``VERSION`` changes with any row change, keeping reports traceable."""

    VERSION: ClassVar[str] = "2026-11-09.1"

    def classify(self, license_raw: str) -> LicenseDecision:
        normalised = " ".join(license_raw.split()).casefold()
        if not normalised or normalised == UNREADABLE.casefold():
            return _unknown()
        decisions: list[LicenseDecision] = []
        for part in filter(None, _SEPARATORS.split(normalised)):
            decision = _recognise(part)
            if decision is None:
                return _unknown()
            decisions.append(decision)
        if not decisions:
            return _unknown()
        if any(decision.license_class is LicenseClass.EXCLUDED_NC_ND for decision in decisions):
            return LicenseDecision(LicenseClass.EXCLUDED_NC_ND, None, frozenset())
        admissible = [decision for decision in decisions if decision.admissible]
        if admissible:
            return min(admissible, key=_permissiveness_key)
        return decisions[0]


def _unknown() -> LicenseDecision:
    return LicenseDecision(LicenseClass.UNKNOWN, None, frozenset())


def _recognise(term: str) -> LicenseDecision | None:
    """Exactly one documented license term, or None. Never a partial match."""
    if term in _CC0_TERMS:
        return LicenseDecision(LicenseClass.PUBLIC_DOMAIN, "CC0-1.0", frozenset())
    if term in _PUBLIC_DOMAIN_TERMS:
        return LicenseDecision(LicenseClass.PUBLIC_DOMAIN, "PDM-1.0", frozenset())
    if term in _GFDL_TERMS:
        return LicenseDecision(LicenseClass.EXCLUDED_GFDL_ONLY, _GFDL_TERMS[term], frozenset())
    match = _CC_TERM.match(term)
    if match is None:
        return None
    version = match.group("version")
    if version not in _CC_VERSIONS:
        return None
    modifier_list = match.group("modifiers").replace("-", " ").split()
    modifiers = set(modifier_list)
    if len(modifier_list) != len(modifiers):
        return None  # repeated modifier such as "cc by-sa-sa 4.0" is not a documented term
    if modifiers & {"nc", "nd"}:
        return LicenseDecision(LicenseClass.EXCLUDED_NC_ND, None, frozenset())
    if modifiers == {"sa"}:
        return LicenseDecision(
            LicenseClass.RECIPROCAL, f"CC-BY-SA-{version}", _obligations(version, share_alike=True)
        )
    return LicenseDecision(
        LicenseClass.PERMISSIVE, f"CC-BY-{version}", _obligations(version, share_alike=False)
    )


def _permissiveness_key(decision: LicenseDecision) -> tuple[int, float]:
    """§2.1 dual-license rule: most permissive class first, then the highest version."""
    version = 0.0
    if decision.license is not None and decision.license.startswith("CC-BY"):
        version = float(decision.license.rsplit("-", 1)[1])
    return (_CLASS_RANK[decision.license_class], -version)


def _obligations(version: str, *, share_alike: bool) -> frozenset[Obligation]:
    obligations = {Obligation.ATTRIBUTION, Obligation.LINK_LICENSE}
    if version >= _INDICATE_CHANGES_FROM:
        obligations.add(Obligation.INDICATE_CHANGES)
    if share_alike:
        obligations.add(Obligation.SHARE_ALIKE)
    return frozenset(obligations)
