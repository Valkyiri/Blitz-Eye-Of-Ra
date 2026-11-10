"""Agreement, disagreement and independence between source statements (factual support of a claim).

A quoted sentence being present in its source says nothing about whether the source is right. What can be
checked by rule, with the evidence that was retrieved, is narrower and is all this module does:

- **disagreement**: two statements that answer the same question give values that differ beyond a tolerance
  (a measure of one dimension, a calendar year, opening times, a price);
- **agreement**: two statements give the same value, or, where the question asks for no value, name the same
  person or place;
- **independence**: two statements come from different publishers and are not copies of one another. Two
  passages of one document, two articles of one publisher and a near-verbatim repetition are not
  independent.

``corroborated`` therefore means exactly "a separately published retrieved statement that also answers the
question states the same value or name". It does not mean true: the publishers of this corpus (Wikipedia,
Wikivoyage, Wikidata) are community-edited Wikimedia projects that copy from one another, none is a primary
or official source, and a false statement that no retrieved source contradicts cannot be told from a true
one. No numeric trust score is assigned to any source.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.question_analysis import (
    AnswerType,
    QuestionIntent,
    QuestionProfile,
    clock_times,
    content_stems,
    counted_values,
    dimension_values,
    match_stem,
    money_amounts,
    stated_years,
)

RELATIVE_TOLERANCE: Final = 0.05
"""Relative difference above which two measures or amounts disagree (``claims.MEASURE_TOLERANCE``)."""
YEAR_TOLERANCE: Final = 100.0
"""Years above which two stated dates disagree (``claims.YEAR_TOLERANCE``): ancient dates are approximate."""
SAME_YEAR: Final = 1.0
"""Two statements corroborate a date only when they state the same year."""
NEAR_DUPLICATE: Final = 0.8
"""Share of the shorter statement's content words found in the other at which two statements count as
copies of one text (a lead sentence repeated, with or without an addition, in the body)."""
_MIN_COPY_WORDS: Final = 8
_CONTAINED: Final = 0.9
"""A statement of at least eight content words that is almost wholly contained in another is a copy of it
with an addition (a lead sentence repeated in the body); a short statement sharing its few words is not."""
YEAR: Final = "year"
CLOCK: Final = "clock"
PRICE: Final = "price"
COUNT: Final = "count"
_NAME: Final = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][\w'’-]{3,}")
_COMMON_NAMES: Final = frozenset(
    match_stem(word)
    for word in [
        "egypt",
        "egyptian",
        "egyptians",
        "arabic",
        "english",
        "greek",
        "wikidata",
        "wikipedia",
        "wikivoyage",
    ]
)

Values = Mapping[str, tuple[float, ...]]


class FactualSupport(StrEnum):
    """How far the retrieved evidence supports what a quoted statement says (never whether it is true)."""

    CORROBORATED = "corroborated"
    """An independent retrieved source that also answers the question states the same value or name."""
    SINGLE_SOURCE = "single_source"
    """Only one publisher among the retrieved passages states it."""
    DISPUTED = "disputed"
    """Another retrieved source states a different value; both are shown and neither is endorsed."""
    UNSUPPORTED = "unsupported"
    """The claim misstates the evidence: an undisclosed disagreement, or agreement that is not there."""
    NOT_ASSESSED = "not_assessed"
    """Not a statement about the world from a text source (identification, confidence), or an overview
    statement that answers no question, for which agreement is not defined."""


def answer_values(text: str, profile: QuestionProfile) -> dict[str, tuple[float, ...]]:
    """The values a sentence states of the kind the question asks for: measures of the asked dimension,
    calendar years for a *when* question, clock times for opening hours, amounts for a price, and the
    number of whatever a *how many* question counts."""
    values: dict[str, tuple[float, ...]] = {}
    if profile.intent is QuestionIntent.DIMENSION:
        for dimension in profile.dimensions or ("size",):
            stated = dimension_values(text, dimension)
            if stated:
                values[dimension] = stated
    elif profile.intent is QuestionIntent.OPENING_HOURS:
        times = clock_times(text)
        if times:
            values[CLOCK] = times
    elif profile.intent is QuestionIntent.PRICE:
        amounts = money_amounts(text)
        if amounts:
            values[PRICE] = amounts
    elif AnswerType.NUMBER in profile.answer_types and profile.required_terms:
        counts = counted_values(text, profile.counted_terms)
        if counts:
            values[COUNT] = counts
    elif AnswerType.DATE in profile.answer_types:
        years = stated_years(text)
        if years:
            values[YEAR] = years
    return values


def values_disagree(left: Values, right: Values, tolerance: float = RELATIVE_TOLERANCE) -> bool:
    """Two statements disagree when, for a kind of value both give, no value of one is close to a value of
    the other: within ``tolerance`` for measures and prices, within a century for years; opening times
    disagree when the two sets of times differ."""
    for key in set(left) & set(right):
        if key == CLOCK:
            if set(left[key]) != set(right[key]):
                return True
            continue
        pairs = [(a, b) for a in left[key] for b in right[key]]
        if not pairs:
            continue
        if key == YEAR:
            if all(abs(a - b) > YEAR_TOLERANCE for a, b in pairs):
                return True
        elif all(abs(a - b) > tolerance * max(abs(a), abs(b)) for a, b in pairs):
            return True
    return False


def values_agree(left: Values, right: Values, tolerance: float = RELATIVE_TOLERANCE) -> bool:
    """Two statements agree when they share a value of one kind: the same year, the same set of opening
    times, or a measure or amount within ``tolerance``."""
    for key in set(left) & set(right):
        if key == CLOCK:
            if set(left[key]) == set(right[key]):
                return True
            continue
        limit_is_absolute = key == YEAR
        for a in left[key]:
            for b in right[key]:
                close = (
                    abs(a - b) <= SAME_YEAR
                    if limit_is_absolute
                    else abs(a - b) <= tolerance * max(abs(a), abs(b))
                )
                if close:
                    return True
    return False


def name_stems(text: str, exclude: frozenset[str] = frozenset()) -> frozenset[str]:
    """Stems of the capitalised words of a sentence (not its first word), without the landmark's own names
    and a few words every source of this corpus uses."""
    stems = {match_stem(word.lower().replace("'", "").replace("’", "")) for word in _NAME.findall(text)}
    return frozenset(stems - exclude - _COMMON_NAMES)


def statements_agree(left: str, right: str, profile: QuestionProfile, exclude: frozenset[str]) -> bool:
    """Whether two sentences that both answer the question say the same thing as far as a rule can tell:
    a shared value when the question asks for one, otherwise a shared name."""
    left_values, right_values = answer_values(left, profile), answer_values(right, profile)
    if left_values or right_values:
        return values_agree(left_values, right_values)
    if profile.quantity:
        return False
    return bool(name_stems(left, exclude) & name_stems(right, exclude))


def near_duplicate(left: str, right: str) -> bool:
    """Two statements that are (almost) the same text: a lead repeated in the body, or one text copied."""
    first, second = set(content_stems(left)), set(content_stems(right))
    if not first or not second:
        return False
    shared = len(first & second)
    if shared / len(first | second) >= NEAR_DUPLICATE:
        return True
    shorter = min(len(first), len(second))
    return shorter >= _MIN_COPY_WORDS and shared / shorter >= _CONTAINED


def independent(left_publisher: str, right_publisher: str, left: str, right: str) -> bool:
    """Different, known publishers and not copies of one text."""
    if not left_publisher or not right_publisher:
        return False
    return left_publisher.casefold() != right_publisher.casefold() and not near_duplicate(left, right)
