"""The question lexicon on disk (tourism product T2): ``data/multilingual/question_lexicon.json``.

Reading fails closed: a file that is not a well-formed lexicon is an error, never an empty lexicon (which
would quietly turn every French, Spanish or Arabic question into "not understood"). Phrasings are written as a
person writes them and folded here into the token form matching runs on.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from eye_of_ra.domain.locales import SOURCE_LOCALE, VERSION, Locale
from eye_of_ra.domain.question_cases import SUPPORTED, Expectation, QuestionCase
from eye_of_ra.domain.question_language import (
    DIMENSIONS,
    REVIEW_STATES,
    WEEKDAYS_EN,
    Intent,
    IntentRule,
    InterpretationStatus,
    LocaleLexicon,
    Phrase,
    QuestionLexicon,
    fold,
    plain_words,
)

FORMAT: Final = 1
MAX_PREFIX: Final = 3
"""Letters joined to the first word of a phrasing."""
MAX_FILLER_WORDS: Final = 3
TOP_FIELDS: Final = frozenset({"format", "version", "note", "english_starters", "locales"})
LOCALE_FIELDS: Final = frozenset(
    {
        "review",
        "prefixes",
        "conjunctions",
        "coordinators",
        "generic_determiners",
        "demonstratives",
        "refused",
        "fillers",
        "interrogatives",
        "intent_fillers",
        "weekdays",
        "dimensions",
        "intents",
        "names",
    }
)
"""Every field a language may have: an unknown one (a misspelt or retired field) is an error, never
ignored."""


class LexiconFileError(ValueError):
    """A question lexicon that cannot be used."""


def _strings(value: Any, where: str) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(item, str) and item.strip() for item in value)
    ):
        raise LexiconFileError(f"{where}: a non-empty list of texts is required")
    return value


def _phrases(value: Any, where: str) -> tuple[Phrase, ...]:
    phrases = tuple(fold(text) for text in _strings(value, where))
    if not all(phrases):
        raise LexiconFileError(f"{where}: a phrasing without words")
    return phrases


def _rules(value: Any, where: str) -> tuple[IntentRule, ...]:
    if not isinstance(value, list) or not value:
        raise LexiconFileError(f"{where}: a non-empty list of rules is required")
    rules = []
    for index, rule in enumerate(value):
        if not isinstance(rule, list) or not rule:
            raise LexiconFileError(f"{where}[{index}]: a rule is a non-empty list of groups")
        rules.append(IntentRule(tuple(_phrases(group, f"{where}[{index}]") for group in rule)))
    return tuple(rules)


def _words(value: Any, where: str, form: Callable[[str], tuple[str, ...]] = fold) -> frozenset[str]:
    """Optional list of single words, in ``form`` (folded, or with accents kept for determiners)."""
    if value is None:
        return frozenset()
    if not isinstance(value, list) or not all(
        isinstance(item, str) and len(form(item)) == 1 and len(fold(item)) == 1 for item in value
    ):
        raise LexiconFileError(f"{where}: single words")
    return frozenset(form(item)[0] for item in value)


def _intent_fillers(value: Any, code: str) -> dict[Intent, frozenset[str]]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise LexiconFileError(f"{code}.intent_fillers: an object of question types is required")
    found: dict[Intent, frozenset[str]] = {}
    for name, words in value.items():
        try:
            intent = Intent(name)
        except ValueError as exc:
            raise LexiconFileError(f"{code}.intent_fillers: {name!r} is not a question type") from exc
        found[intent] = _words(words, f"{code}.intent_fillers.{name}")
    return found


def _locale(code: str, data: Any) -> LocaleLexicon:
    if not isinstance(data, Mapping):
        raise LexiconFileError(f"{code}: an object is required")
    unknown = sorted(set(data) - LOCALE_FIELDS)
    if unknown:
        raise LexiconFileError(f"{code}: unknown fields {unknown}")
    try:
        locale = Locale(code)
    except ValueError as exc:
        raise LexiconFileError(f"{code}: not a supported locale") from exc
    if locale is SOURCE_LOCALE:
        raise LexiconFileError("en: English questions are used as written and have no lexicon")
    review = data.get("review")
    if review not in REVIEW_STATES:
        raise LexiconFileError(f"{code}: review must be one of {', '.join(sorted(REVIEW_STATES))}")
    intents_data = data.get("intents")
    if not isinstance(intents_data, Mapping):
        raise LexiconFileError(f"{code}: intents are required")
    intents: dict[Intent, tuple[IntentRule, ...]] = {}
    for name, rules in intents_data.items():
        try:
            intent = Intent(name)
        except ValueError as exc:
            raise LexiconFileError(f"{code}.intents: {name!r} is not a question type") from exc
        if intent is Intent.DIMENSION:
            raise LexiconFileError(f"{code}.intents: dimension questions are found by their dimension words")
        intents[intent] = _rules(rules, f"{code}.intents.{name}")
    fillers: set[str] = set()
    filler_phrases: list[Phrase] = []
    for text in _strings(data.get("fillers"), f"{code}.fillers"):
        folded = fold(text)
        if not folded or len(folded) > MAX_FILLER_WORDS:
            raise LexiconFileError(f"{code}.fillers: a filler is one to {MAX_FILLER_WORDS} words")
        if len(folded) == 1:
            fillers.add(folded[0])
        else:
            filler_phrases.append(folded)
    weekdays_data = data.get("weekdays")
    if not isinstance(weekdays_data, list) or len(weekdays_data) != len(WEEKDAYS_EN):
        raise LexiconFileError(f"{code}.weekdays: seven days, Monday first")
    dimensions_data = data.get("dimensions")
    if not isinstance(dimensions_data, Mapping) or set(dimensions_data) != set(DIMENSIONS):
        raise LexiconFileError(f"{code}.dimensions: exactly {', '.join(DIMENSIONS)}")
    names_data = data.get("names")
    if not isinstance(names_data, Mapping) or not names_data:
        raise LexiconFileError(f"{code}.names: landmark names are required")
    refused_data = data.get("refused")
    refused = _phrases(refused_data, f"{code}.refused") if refused_data else ()
    conjunctions = data.get("conjunctions", [])
    if not isinstance(conjunctions, list) or not all(
        isinstance(item, str) and len(fold(item)) == 1 and len(item) == 1 for item in conjunctions
    ):
        raise LexiconFileError(f"{code}.conjunctions: single letters")
    prefixes = data.get("prefixes", [])
    if not isinstance(prefixes, list) or not all(
        isinstance(item, str) and len(fold(item)) == 1 and 1 <= len(item) <= MAX_PREFIX for item in prefixes
    ):
        raise LexiconFileError(f"{code}.prefixes: one to {MAX_PREFIX} letters each")
    return LocaleLexicon(
        locale=locale,
        review=str(review),
        intents=intents,
        fillers=frozenset(fillers),
        filler_phrases=tuple(filler_phrases),
        weekdays=tuple(_phrases(day, f"{code}.weekdays[{index}]") for index, day in enumerate(weekdays_data)),
        dimensions={
            name: _phrases(dimensions_data[name], f"{code}.dimensions.{name}") for name in DIMENSIONS
        },
        names={str(key): tuple(_strings(value, f"{code}.names.{key}")) for key, value in names_data.items()},
        prefixes=tuple(fold(prefix)[0] for prefix in prefixes),
        conjunctions=tuple(fold(letter)[0] for letter in conjunctions),
        coordinators=_words(data.get("coordinators"), f"{code}.coordinators"),
        generic_determiners=_words(
            data.get("generic_determiners"), f"{code}.generic_determiners", plain_words
        ),
        demonstratives=_words(data.get("demonstratives"), f"{code}.demonstratives", plain_words),
        intent_fillers=_intent_fillers(data.get("intent_fillers"), code),
        refused=refused,
        interrogatives=_interrogatives(data.get("interrogatives"), code, frozenset(fillers)),
    )


def _interrogatives(value: Any, code: str, fillers: frozenset[str]) -> frozenset[str]:
    """Interrogatives are fillers (understood everywhere but in a yes-or-no question): one that is not a
    filler would be a dead entry, a sign of a mistyped word."""
    words = _words(value, f"{code}.interrogatives")
    if not words <= fillers:
        raise LexiconFileError(f"{code}.interrogatives: every interrogative is also a filler")
    return words


def _expectation(value: Any, where: str) -> Expectation:
    if not isinstance(value, Mapping):
        raise LexiconFileError(f"{where}: an expectation object is required")
    try:
        status = InterpretationStatus(str(value.get("status")))
    except ValueError as exc:
        raise LexiconFileError(f"{where}: unknown status") from exc
    weekdays, mentioned = value.get("weekdays"), value.get("mentioned")
    return Expectation(
        status=status,
        intent=value.get("intent"),
        dimension=value.get("dimension"),
        weekdays=tuple(int(day) for day in weekdays) if isinstance(weekdays, list) else None,
        mentioned=tuple(str(item) for item in mentioned) if isinstance(mentioned, list) else None,
    )


def read_question_cases(path: Path) -> tuple[dict[str, Any], tuple[QuestionCase, ...]]:
    """The development cases (``data/corpus/eval/multilingual-*.json``): grouped questions are expanded, one
    case per language; the English question of a group is expected to be used as asked."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise LexiconFileError(f"{path.name}: not readable JSON") from exc
    if not isinstance(data, Mapping) or data.get("format") != FORMAT:
        raise LexiconFileError(f"{path.name}: not a format {FORMAT} case file")
    cases: list[QuestionCase] = []
    try:
        for group in data.get("groups", []):
            expect = _expectation(group["expect"], str(group["group_id"]))
            for code, question in group["questions"].items():
                if question is None:
                    continue
                locale = Locale(code)
                cases.append(
                    QuestionCase(
                        case_id=f"{group['group_id']}:{code}",
                        locale=locale,
                        landmark_id=str(group["landmark_id"]),
                        category=SUPPORTED,
                        question=str(question),
                        expect=Expectation(InterpretationStatus.AS_ASKED)
                        if locale is SOURCE_LOCALE
                        else expect,
                        group_id=str(group["group_id"]),
                    )
                )
        for item in data.get("cases", []):
            question = item.get("question")
            cases.append(
                QuestionCase(
                    case_id=str(item["case_id"]),
                    locale=Locale(item["locale"]),
                    landmark_id=str(item["landmark_id"]),
                    category=str(item["category"]),
                    question=None if question is None else str(question),
                    expect=_expectation(item["expect"], str(item["case_id"])),
                )
            )
    except (KeyError, TypeError, ValueError) as exc:
        raise LexiconFileError(f"{path.name}: a malformed case or group") from exc
    if not cases or len({case.case_id for case in cases}) != len(cases):
        raise LexiconFileError(f"{path.name}: no cases, or duplicate case ids")
    header = {key: value for key, value in data.items() if key not in {"groups", "cases"}}
    return header, tuple(cases)


def read_question_lexicon(path: Path) -> QuestionLexicon:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise LexiconFileError(f"{path.name}: not readable JSON") from exc
    if not isinstance(data, Mapping) or data.get("format") != FORMAT:
        raise LexiconFileError(f"{path.name}: not a format {FORMAT} question lexicon")
    unknown = sorted(set(data) - TOP_FIELDS)
    if unknown:
        raise LexiconFileError(f"{path.name}: unknown fields {unknown}")
    version = data.get("version")
    if not isinstance(version, str) or not VERSION.match(version):
        raise LexiconFileError(f"{path.name}: version must be MAJOR.MINOR.PATCH")
    locales = data.get("locales")
    if not isinstance(locales, Mapping) or not locales:
        raise LexiconFileError(f"{path.name}: no locales")
    starters = {
        token for text in _strings(data.get("english_starters"), "english_starters") for token in fold(text)
    }
    parsed = {
        lexicon.locale: lexicon for lexicon in (_locale(str(code), value) for code, value in locales.items())
    }
    return QuestionLexicon(version=version, locales=parsed, english_starters=frozenset(starters))
