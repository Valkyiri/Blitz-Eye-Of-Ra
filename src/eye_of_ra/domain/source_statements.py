"""Sentences of a retrieved passage with the context needed to quote one of them honestly.

A passage is split into sentences; each sentence keeps the sentence before it (the antecedent of a leading
"It" or "He"), the travel-guide listing it belongs to (``1 Citadel of Qaitbay, ... Daily 9AM-8PM. ...
LE150 ... (updated Oct 2024)`` is one listing: its head names what the hours and the price are about) and
the update date that covers it. The generator quotes sentences from these units and the verifier re-derives
them from the cited passage, so both read the source the same way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Final

# A sentence ends at ., ! or ? (optionally followed by a closing quote or bracket before a capital letter),
# then whitespace, except after common abbreviations.
_AFTER_STOP: Final = (
    r"(?<=[.!?])(?<!\bc\.)(?<!\bca\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bd\.)(?<!\blit\.)(?<!\bSt\.)(?<!\bDr\.)"
    r"(?<!\bMt\.)(?<!\bNo\.)(?<!\bvs\.)\s+"
)
_AFTER_CLOSING_QUOTE: Final = r"(?<=[.!?][\"”’)\]])\s+(?=[\"“‘(\[]?[A-Z0-9])"
_SENTENCE_END: Final = re.compile(f"{_AFTER_STOP}|{_AFTER_CLOSING_QUOTE}")
_LISTING_HEAD: Final = re.compile(r"^(?P<number>\d{1,2})\s+(?P<name>[A-Z][^.,(]{1,80}?)\s*(?=[.,(]|$)")
_UPDATED: Final = re.compile(
    r"\(\s*(?:last\s+)?updated\s+(?P<month>[A-Z][a-z]{2,8})\.?\s+(?P<year>\d{4})\s*\)"
)
_AS_OF: Final = re.compile(r"\bas\s+of\s+(?P<month>[A-Z][a-z]{2,8})\.?\s+(?P<year>\d{4})\b")
_MONTHS: Final = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_MONTH_LABELS: Final = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LEADING_REFERENCE: Final = re.compile(
    r"^(it|its|it's|he|his|she|her|they|their|them|this|these|those|here|there|"
    r"located|situated|built|carved|constructed|erected|dedicated|set\s+on|standing|lying|being)\b",
    re.IGNORECASE,
)
_MIN_STATEMENT_CHARS: Final = 4
_MIN_SENTENCE_WORDS: Final = 4


class SourceClass(StrEnum):
    """What kind of source a document is. The class describes how a source is made, never how far it can
    be trusted: no class is treated as true, and none carries a score. This corpus holds only the three
    community-edited kinds; it has no primary and no official source, so no claim can be traced to one."""

    PRIMARY = "primary"
    OFFICIAL = "official"
    ENCYCLOPEDIC = "encyclopedic"
    """A community-edited encyclopedia article (Wikipedia): a tertiary source."""
    TRAVEL_GUIDE = "travel_guide"
    """A community-edited travel guide (Wikivoyage): practical information, dated by its editors if at all."""
    STRUCTURED_DATA = "structured_data"
    """Community-edited structured statements (Wikidata), often imported from an encyclopedia article."""
    UNKNOWN = "unknown"


_SOURCE_CLASSES: Final = {
    "wikipedia": SourceClass.ENCYCLOPEDIC,
    "wikivoyage": SourceClass.TRAVEL_GUIDE,
    "wikidata": SourceClass.STRUCTURED_DATA,
}


def source_class(kind: str) -> SourceClass:
    """The class of a catalogued source kind; anything the catalogue does not define is ``unknown``."""
    return _SOURCE_CLASSES.get(kind, SourceClass.UNKNOWN)


@dataclass(frozen=True, slots=True)
class SourceInfo:
    """What an answer needs to attribute a statement: who published the document, its title, the pinned
    revision and when it was retrieved."""

    doc_id: str
    title: str
    publisher: str
    kind: str = "wikipedia"
    revision_id: int | None = None
    retrieved_at: str = ""

    @property
    def source_class(self) -> SourceClass:
        return source_class(self.kind)

    @property
    def retrieved_date(self) -> str:
        """The ISO date (``YYYY-MM-DD``) of retrieval, or an empty string when it is not recorded."""
        day = self.retrieved_at[:10]
        return day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else ""


@dataclass(frozen=True, slots=True)
class MonthStamp:
    """A month a source gives for its own information (``updated Oct 2024``)."""

    year: int
    month: int

    @property
    def label(self) -> str:
        return f"{_MONTH_LABELS[self.month - 1]} {self.year}"

    def age_days(self, today: date) -> int:
        """Days from the first day of the stamped month to ``today`` (never negative)."""
        return max(0, (today - date(self.year, self.month, 1)).days)


@dataclass(frozen=True, slots=True)
class SourceSentence:
    """One sentence of a passage, verbatim apart from collapsed whitespace."""

    index: int
    text: str
    previous: str | None = None
    listing: str | None = None
    updated: MonthStamp | None = None
    is_listing_head: bool = False
    joined: bool = False
    """Two adjacent sentences quoted as one statement (the second opens with a reference to the first)."""

    @property
    def leads_with_reference(self) -> bool:
        """The sentence opens with a pronoun, demonstrative or participle whose subject is named in the
        sentence before it (``It was built ...``, ``Located opposite ...``)."""
        return bool(_LEADING_REFERENCE.match(self.text))

    @property
    def context(self) -> str:
        """The sentence together with the name of the guide listing it belongs to."""
        return f"{self.listing} {self.text}" if self.listing else self.text

    @property
    def is_complete(self) -> bool:
        """A proper sentence (capital letter, digit or quote first, at least four words) or any statement
        of a guide listing, where ``6AM-5PM.`` is a complete entry."""
        if self.listing:
            return True
        first = self.text[:1]
        return (first.isupper() or first.isdigit() or first in '"“‘(') and len(
            self.text.split()
        ) >= _MIN_SENTENCE_WORDS

    def with_previous(self) -> SourceSentence | None:
        """This sentence joined to the one before it, for a sentence whose subject is named there. ``None``
        when it does not open with a reference or has no predecessor."""
        if not self.previous or not self.leads_with_reference:
            return None
        return SourceSentence(
            index=self.index,
            text=f"{self.previous} {self.text}",
            previous=None,
            listing=self.listing,
            updated=self.updated,
            is_listing_head=False,
            joined=True,
        )


def collapse(text: str) -> str:
    return " ".join(text.split())


def parse_month(month: str, year: str) -> MonthStamp | None:
    number = _MONTHS.get(month.lower())
    if number is None:
        return None
    return MonthStamp(int(year), number)


def split_sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_END.split(collapse(text)) if part]


def source_sentences(text: str) -> list[SourceSentence]:
    """The quotable sentences of a passage with their listing and update-date context. Update markers
    (``(updated Oct 2024)``) are not statements: they date the sentences of their listing, or of the passage
    from its start when no listing opened before them, and they close that listing."""
    drafts: list[_Draft] = []
    state = _ListingState()
    for part in split_sentences(text):
        marker = _UPDATED.search(part)
        if marker is None:
            _add_statement(part, drafts, state)
            continue
        _add_statement(part[: marker.start()].strip(), drafts, state)
        stamp = parse_month(marker.group("month"), marker.group("year"))
        if stamp is not None:
            for draft in drafts[state.group_start :]:
                if draft.stamp is None:
                    draft.stamp = stamp
        state.listing = None
        state.group_start = len(drafts)
        _add_statement(part[marker.end() :].strip(), drafts, state)
    return [
        SourceSentence(
            index=index,
            text=draft.text,
            previous=drafts[index - 1].text if index else None,
            listing=draft.listing,
            updated=draft.stamp,
            is_listing_head=draft.is_head,
        )
        for index, draft in enumerate(drafts)
    ]


@dataclass(slots=True)
class _Draft:
    text: str
    listing: str | None
    is_head: bool
    stamp: MonthStamp | None


@dataclass(slots=True)
class _ListingState:
    listing: str | None = None
    group_start: int = 0


def _add_statement(statement: str, drafts: list[_Draft], state: _ListingState) -> None:
    if len(statement) < _MIN_STATEMENT_CHARS:
        return
    head = _LISTING_HEAD.match(statement)
    if head:
        state.listing = collapse(head.group("name"))
        state.group_start = len(drafts)
    inline = _AS_OF.search(statement)
    stamp = parse_month(inline.group("month"), inline.group("year")) if inline else None
    drafts.append(_Draft(statement, state.listing, bool(head), stamp))


def locate(passage_text: str, quote: str) -> SourceSentence | None:
    """The sentence of the passage that a quotation is (or is the beginning of), with its context; ``None``
    for a quotation that spans several sentences or is not a sentence of the passage."""
    needle = collapse(quote)
    if not needle:
        return None
    for sentence in source_sentences(passage_text):
        if sentence.text == needle or sentence.text.startswith(needle):
            return sentence
    return None


def contains_quote(passage_text: str, quote: str) -> bool:
    """Whether ``quote`` occurs verbatim in the passage, comparing with collapsed whitespace only."""
    needle = collapse(quote)
    return bool(needle) and needle in collapse(passage_text)
