"""Where a supported landmark is, as one cited source records it (tourism product T4, D-043).

The text corpus already holds, per landmark, the structured statements of its Wikidata item, written by the
corpus builder from one fixed template: ``Wikidata records the coordinates of <label> (<Q-id>) as <lat>,
<lon>.`` (latitude and longitude written with five decimal places by the builder whatever the source's
precision, which the corpus does not record). This module reads that statement back, with the provenance of
its document, and nothing else: no coordinate is geocoded, typed in or taken from an uncited place.

Only a statement about the document's own item counts: the document is a Wikidata item document
(``wikidata:<Q-id>@<revision>``) that the source catalogue cites for the landmark, with an admissible license
(``domain/licensing.py``), and the statement names that item with the document's title. The builder writes
an item's label and description verbatim, so text on Wikidata could imitate the sentence. The sentence is
therefore read only where the builder puts it: directly after the document's header ("Wikidata item <Q-id>
is labelled '<title>'", then " and described as '<description>'." with no quotation mark inside the
description, or "."), since the coordinates are the first statement the builder renders, and with no
description closing after it (see ``_trusted``). A coordinate sentence anywhere else, about another item or
label, or not in the builder's form makes that document untrusted (fail closed). Text planted on Wikidata can
therefore withhold a location but not supply one; recording coordinates as structured data would remove even
that, and needs a corpus rebuild, outside T4 (D-043).

A location is never presented as more than it is:

- ``scope`` says whether the cited item is the monument itself (``landmark``) or the site that holds it
  (``site``); for a site, the position is the site's, not the monument's;
- ``independent_sources`` is the number of independent sources that agree within 100 metres, and
  ``validation`` says the same in words: ``single_source`` (not cross-checked; PRODUCT_SPEC.md T4 asks for two
  before a map relies on a location) or ``cross_checked``. Nothing in this module cross-checks yet, so every
  location it gives is ``single_source``;
- ``format_decimals`` is the number of decimal places the builder writes (a format, not a precision); the
  source's own precision is unknown, so a client shows the value as approximate;
- two different coordinate statements for one landmark are a conflict: no location is given (fail closed),
  and so is a statement outside the valid ranges.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.licensing import LicenseTable

COORDINATE_STATEMENT: Final = re.compile(
    r"Wikidata records the coordinates of (?P<label>[^()]+?) \((?P<qid>Q[0-9]+)\) as "
    r"(?P<latitude>-?[0-9]{1,2}\.[0-9]{5}), (?P<longitude>-?[0-9]{1,3}\.[0-9]{5})\."
)
"""The corpus builder's sentence for a Wikidata coordinate (``adapters/corpus.py``, property P625)."""
ANY_COORDINATE_STATEMENT: Final = re.compile(r"Wikidata records the coordinates of ")
"""The start of that sentence, however it continues: a cited document holding one that does not match the
full pattern for its own item is not trusted."""
ITEM_DOCUMENT: Final = re.compile(r"wikidata:(?P<qid>Q[0-9]+)@[0-9]+")
"""The corpus id of a Wikidata item document at one revision."""
SCOPES: Final = frozenset({"landmark", "site"})
"""What a cited item may describe for its position to be used: the monument, or the site that holds it."""
MAX_LATITUDE: Final = 90.0
MAX_LONGITUDE: Final = 180.0
FORMAT_DECIMALS: Final = 5
"""Decimal places the corpus builder writes for every coordinate (the pattern above accepts no other); a
format, not a measure of precision."""
SINGLE_SOURCE: Final = "single_source"
CROSS_CHECKED: Final = "cross_checked"
CROSS_CHECK_MINIMUM: Final = 2
"""Independent sources that must agree (within 100 metres) before a location counts as cross-checked."""
_LICENSES: Final = LicenseTable()


@dataclass(frozen=True, slots=True)
class StatementSource:
    """The document a coordinate statement is quoted from, as the landmark catalogue lists it."""

    doc_id: str
    title: str
    publisher: str
    url: str
    license: str
    scope: str
    retrieved_at: str = ""


@dataclass(frozen=True, slots=True)
class LandmarkLocation:
    """A position recorded by one cited source, with what it describes and how far it was checked."""

    latitude: float
    longitude: float
    scope: str
    item: str
    statement: str
    source: StatementSource
    independent_sources: int = 1
    format_decimals: int = FORMAT_DECIMALS

    @property
    def validation(self) -> str:
        """``cross_checked`` only with enough independent sources; ``single_source`` otherwise."""
        return CROSS_CHECKED if self.independent_sources >= CROSS_CHECK_MINIMUM else SINGLE_SOURCE


def _usable(source: StatementSource | None) -> bool:
    """A cited Wikidata item document about the monument or its site, under an admissible license."""
    return (
        source is not None
        and source.scope in SCOPES
        and ITEM_DOCUMENT.fullmatch(source.doc_id) is not None
        and _LICENSES.classify(source.license).admissible
    )


def _header(qid: str, title: str) -> re.Pattern[str]:
    """The builder's first sentence of an item document, up to where its first statement starts."""
    return re.compile(
        rf"Wikidata item {re.escape(qid)} is labelled '{re.escape(title)}'(?: and described as '[^']*')?\. "
    )


def _trusted(text: str, matches: Sequence[re.Match[str]], qid: str, title: str) -> bool:
    """Whether every coordinate sentence of a document is the builder's own, about its own item.

    It follows the header directly, and no description closes after it: the builder ends a description
    with ``'.``, so a sentence planted inside one (even one that imitates the end of the header) is always
    followed by that mark, while the builder's statements never write it."""
    if len(ANY_COORDINATE_STATEMENT.findall(text)) != len(matches):
        return False  # a coordinate sentence the builder did not write in its own form
    header = _header(qid, title)
    return all(
        match["qid"] == qid
        and match["label"] == title
        and header.fullmatch(text, 0, match.start()) is not None
        and "'." not in text[match.end() :]
        for match in matches
    )


def find_location(
    statements: Sequence[tuple[str, str]], documents: Mapping[str, StatementSource]
) -> LandmarkLocation | None:
    """The landmark's location from its structured statements, given as (document id, text) pairs.

    Only a statement of a usable document (see ``_usable``) about that document's own item and title, where
    the builder writes it, counts (``_trusted``). The monument's own position is used when its documents give
    one; the site's otherwise. ``None`` when the scope used has no such statement, when a document of it is
    untrusted, when two of its statements disagree, or when a value is outside the valid ranges; an untrusted
    monument document also gives ``None`` rather than the site's position."""
    by_scope: dict[str, dict[tuple[str, str], tuple[str, str, StatementSource]]] = {}
    untrusted: set[str] = set()
    for doc_id, text in statements:
        source = documents.get(doc_id)
        own = ITEM_DOCUMENT.fullmatch(doc_id)
        if source is None or own is None or not _usable(source):
            continue
        matches = list(COORDINATE_STATEMENT.finditer(text))
        if not _trusted(text, matches, own["qid"], source.title):
            untrusted.add(source.scope)
            continue
        for match in matches:
            key = (match["latitude"], match["longitude"])
            by_scope.setdefault(source.scope, {}).setdefault(key, (match["qid"], match.group(0), source))
    # the monument's own position when a cited document gives it; the site's otherwise
    scope = "landmark" if by_scope.get("landmark") or "landmark" in untrusted else "site"
    found = by_scope.get(scope, {})
    if scope in untrusted or len(found) != 1:
        return None
    (latitude_text, longitude_text), (qid, statement, source) = next(iter(found.items()))
    latitude, longitude = float(latitude_text), float(longitude_text)
    if not (abs(latitude) <= MAX_LATITUDE and abs(longitude) <= MAX_LONGITUDE):
        return None
    return LandmarkLocation(
        latitude=latitude,
        longitude=longitude,
        scope=source.scope,
        item=qid,
        statement=statement,
        source=source,
    )
