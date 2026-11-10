"""Whose fact a statement states: the identified monument alone, or the site or group it belongs to.

A landmark can share its name with its site (the registry lists ``Abu Simbel`` as an alias of the Great
Temple and as the name of the site that also holds the Small Temple), and the documents of such a site
describe several monuments together. "In total the temples were cut into 1,036 blocks" is a fact about the
site; quoting it for a question about the Great Temple alone would attribute a collective figure to one
monument. This module decides, by rule and from the registry only:

- which names denote the monument individually (its aliases that are neither the site's name nor a
  collective name such as ``Abu Simbel temples``, plus the short forms a site's own document uses:
  ``Great Temple`` for ``Great Temple of Abu Simbel``);
- whether a question asks about the monument or about the site (``QuestionScope``);
- whether a sentence states something about the monument or about the site or several monuments together
  (``StatementScope``).

A count, measure or amount stated for the site never answers a question about the monument. Other
site-level statements (a date, a reason, a definition) may be quoted, but the claim keeps its scope and the
answer says so. The rules read word forms, not grammar, so they are conservative approximations: a sentence
is site-level when a collective expression stands where its subject normally is, or when it states a total.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.source_statements import collapse, locate
from eye_of_ra.domain.taxonomy import Landmark, LandmarkRegistry

_SUBJECT_REGION_CHARS: Final = 60
"""A collective expression counts as the subject of a sentence when it starts within this many characters."""
_MIN_SHORT_NAME_WORDS: Final = 2
_COLLECTIVE_NOUNS: Final = (
    r"temples|pyramids|monuments|tombs|mosques|churches|citadels|forts|fortresses|towers|obelisks|"
    r"sphinxes|palaces|museums|buildings|structures|complex|complexes|necropolis"
)
_COLLECTIVE: Final = re.compile(rf"\b(?:both|{_COLLECTIVE_NOUNS})\b", re.IGNORECASE)
_TOTAL: Final = re.compile(
    r"\b(?:in\s+total|in\s+all|altogether|combined|collectively|as\s+a\s+whole|taken\s+together|"
    r"both\s+(?:temples|pyramids|monuments|tombs|buildings|structures))\b",
    re.IGNORECASE,
)


class StatementScope(StrEnum):
    MONUMENT = "monument"
    """The sentence is about the identified monument itself."""
    SITE = "site"
    """The sentence is about the site, a complex or several monuments together."""


class QuestionScope(StrEnum):
    INDIVIDUAL = "individual"
    """The question is about the monument in the photograph (it names it individually, or names nothing)."""
    SITE = "site"
    """The question is about the site or several monuments together (``the temples``, ``the complex``)."""


@dataclass(frozen=True, slots=True)
class LandmarkNames:
    """The names of one landmark split by what they denote."""

    landmark_id: str
    individual: AliasTable
    """Names of the monument alone, including the short forms used inside its site's documents."""
    site: AliasTable | None
    """Names shared with the site or denoting several monuments (``None`` when there are none)."""
    site_label: str
    """The site's English name, for a notice that has to name the wider scope."""

    def names_monument(self, text: str) -> bool:
        return bool(text) and self.individual.names(text, self.landmark_id)

    def names_site(self, text: str) -> bool:
        return bool(text) and self.site is not None and self.site.names(text, self.landmark_id)


def landmark_names(
    registry: LandmarkRegistry, landmark: Landmark, aliases: AliasTable | None
) -> LandmarkNames:
    """Split the landmark's names (registry and built aliases) into individual and site-level ones."""
    site = registry.site(landmark.site_id)
    site_names = [name for name in ((site.name_en, site.name_ar) if site else ()) if name]
    site_keys = {AliasTable.normalised(name) for name in site_names}
    known = list(aliases.for_landmark(landmark.id)) if aliases is not None else []
    for name in (landmark.name_en, landmark.name_ar, *landmark.aliases_en):
        if name and name not in known:
            known.append(name)
    individual: list[str] = []
    shared: list[str] = list(site_names)
    for name in known:
        if AliasTable.normalised(name) in site_keys or _COLLECTIVE.search(name):
            shared.append(name)
        else:
            individual.append(name)
    for name in list(individual):
        short = _short_form(name, site_names)
        if short and short not in individual:
            individual.append(short)
    if not individual:
        raise DomainError(f"landmark {landmark.id} has no name of its own apart from its site")
    return LandmarkNames(
        landmark_id=landmark.id,
        individual=_table(landmark.id, individual),
        site=_table(landmark.id, shared) if shared else None,
        site_label=site.name_en if site else "",
    )


def _table(landmark_id: str, names: list[str]) -> AliasTable:
    usable: list[Alias] = []
    for name in names:
        try:
            usable.append(Alias(landmark_id, name, "und"))
        except DomainError:
            continue  # too short to match safely
    return AliasTable(usable)


def _short_form(name: str, site_names: list[str]) -> str | None:
    """``Great Temple of Abu Simbel`` -> ``Great Temple``: how the site's own document names the monument."""
    for site_name in site_names:
        pattern = re.compile(rf"\s+(?:of|at|in)\s+{re.escape(site_name)}\s*$", re.IGNORECASE)
        short = pattern.sub("", name).strip()
        if short != name and len(short.split()) >= _MIN_SHORT_NAME_WORDS:
            return short
    return None


def question_scope(question: str | None, names: LandmarkNames) -> QuestionScope:
    """``individual`` when the question names the monument by one of its own names or names nothing (the
    photograph is the subject); ``site`` when it speaks of the site or of several monuments."""
    if not question:
        return QuestionScope.INDIVIDUAL
    if names.individual.detect(question):
        return QuestionScope.INDIVIDUAL
    if _COLLECTIVE.search(question) or _TOTAL.search(question):
        return QuestionScope.SITE
    if names.site is not None and names.site.detect(question):
        return QuestionScope.SITE
    return QuestionScope.INDIVIDUAL


def statement_scope(
    text: str, names: LandmarkNames, *, listing: str | None = None, previous: str | None = None
) -> StatementScope:
    """Scope of one source sentence. A sentence in the monument's own guide listing, or one that names the
    monument individually, is about the monument. Otherwise it is site-level when it states a total, when a
    collective expression or the site's name stands in its subject region, or when it opens with a reference
    to a site-level sentence before it (``previous``)."""
    if listing and names.individual.is_alias(listing, names.landmark_id):
        return StatementScope.MONUMENT
    if names.names_monument(text):
        return StatementScope.MONUMENT
    if _TOTAL.search(text):
        return StatementScope.SITE
    head = text[:_SUBJECT_REGION_CHARS]
    if _COLLECTIVE.search(head) or names.names_site(head):
        return StatementScope.SITE
    if previous:
        return statement_scope(previous, names)
    return StatementScope.MONUMENT


def quote_scope(
    passage_text: str, quote: str, names: LandmarkNames, *, listing: str | None = None
) -> StatementScope:
    """Scope of a quotation as it stands in its passage. The generator and the verifier both call this with
    the cited passage, so a claim's scope is always re-derived from the source, never taken on trust. A
    quotation that opens with a reference (``It was relocated ...``) takes the scope of the sentence
    before it."""
    sentence = locate(passage_text, quote)
    previous = sentence.previous if sentence is not None and sentence.leads_with_reference else None
    return statement_scope(collapse(quote), names, listing=listing, previous=previous)


def scope_conflict(question: QuestionScope, statement: StatementScope, *, quantity: bool) -> bool:
    """A count, measure or amount stated for the site does not answer a question about the monument."""
    return quantity and question is QuestionScope.INDIVIDUAL and statement is StatementScope.SITE
