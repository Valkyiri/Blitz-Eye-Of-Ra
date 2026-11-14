"""Questions in the visitor's language (tourism product T2).

The answer layer understands English questions (``question_analysis``) and quotes English sources. A question
written in French, Spanish or Arabic is not translated: it is matched against a closed, curated list of
question types (what it is, when it was built, who built it, where it is, its size, opening hours, whether it
is open, ticket prices, how to get there, an overview), each written as phrasings per language in a versioned
lexicon. A question that matches exactly one type, and contains nothing else than that type's phrasings, the
names of landmarks, days of the week, dimension words and listed filler words, is answered with a fixed
English question of the same type (``query``), which the unchanged English pipeline answers from the same
evidence with the same citations. Anything else is not answered: a question with a word that is not
understood, a question that asks two things (joined by a coordinator or in two sentences), names two
landmarks or joins a landmark to something else, a question the lexicon lists as outside the closed list
(``d'où``: where something comes from). A question is therefore never replaced by a different one; when the
reading is uncertain the answer abstains.

Matching runs on a folded form (Unicode NFKC, case folding, Latin accents and Arabic letter variants folded,
apostrophes and hyphens split) that is used only for matching: the question itself is kept as the visitor
wrote it. Punctuation that ends a sentence or a clause (``?``, ``؟``, ``,``) separates sentences: a
question-type phrasing never spans two, and the parts of a rule are in one. Determiners are recognised on
the words with their accents (Spanish ``está``, *is*, is not the demonstrative ``esta``). Landmark identity
never depends on the language: names map to the stable ids of the registry.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, TypeVar

from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.locales import SOURCE_LOCALE, Locale
from eye_of_ra.domain.text_normalization import normalize_text

MAX_TOKENS: Final = 40
"""A longer question is not interpreted (a question about one landmark is short; matching stays bounded)."""
MAX_PHRASE_TOKENS: Final = 8
_SPLIT: Final = re.compile(
    "[" + re.escape("'`-" + "".join(map(chr, (0x2019, 0x02BC, 0x00B4, 0x2010, 0x2011, 0x2013)))) + "]"
)
_WORD: Final = re.compile(r"\w+", re.UNICODE)
_ARABIC_PUNCTUATION: Final = "".join(map(chr, (0x061F, 0x060C, 0x061B)))
_SENTENCE_END: Final = re.compile("[" + re.escape("?!.;:,¿¡" + _ARABIC_PUNCTUATION) + "]")
"""Punctuation between two sentences or clauses (``?``, ``¿``, Arabic question mark, comma and semicolon)."""
GENERIC_NAME_TOKENS: Final = 2
"""A name this short after a determiner may be a common noun (``un sphinx``, ``una gran pirámide``)."""
_K = TypeVar("_K")


class InterpretationStatus(StrEnum):
    AS_ASKED = "as_asked"
    """English: the question is used as written, exactly as before T2."""
    OVERVIEW = "overview"
    """No question: the answer is an overview, as before."""
    INTERPRETED = "interpreted"
    """One supported question type was recognised; ``query`` is its English form."""
    ENGLISH = "english"
    """A page in another language, a question written in English: used as written."""
    NOT_UNDERSTOOD = "not_understood"
    AMBIGUOUS = "ambiguous"
    """Two question types, two dimensions or two landmarks in one question."""


USABLE: Final = frozenset(
    {
        InterpretationStatus.AS_ASKED,
        InterpretationStatus.OVERVIEW,
        InterpretationStatus.INTERPRETED,
        InterpretationStatus.ENGLISH,
    }
)


class Intent(StrEnum):
    """The question types understood in every language (a subset of ``question_analysis.QuestionIntent``)."""

    OVERVIEW = "overview"
    DEFINITION = "definition"
    BUILD_DATE = "build_date"
    BUILDER = "builder"
    LOCATION = "location"
    DIMENSION = "dimension"
    OPENING_HOURS = "opening_hours"
    OPENING_STATUS = "opening_status"
    PRICE = "price"
    ACCESS = "access"


WEAK_INTENTS: Final = frozenset({Intent.OVERVIEW, Intent.DEFINITION})
"""Matched by generic phrasings (``what is``): dropped when a specific type matches as well."""
SUBSUMES: Final = {Intent.OPENING_HOURS: frozenset({Intent.OPENING_STATUS})}
"""``at what time is it open`` is an hours question, not two questions."""
DAY_INTENTS: Final = frozenset({Intent.OPENING_HOURS, Intent.OPENING_STATUS})
YES_NO_INTENTS: Final = frozenset({Intent.OPENING_STATUS})
"""Questions answered yes or no: an interrogative word in one asks something else."""
DIMENSIONS: Final = ("height", "length", "width", "size", "weight")
REVIEW_STATES: Final = frozenset({"draft", "reviewed"})

_SUBJECT_IT: Final = "it"
QUERY_TEMPLATES: Final = {
    Intent.DEFINITION: "What is {subject}?",
    Intent.BUILD_DATE: "When was {subject} built?",
    Intent.BUILDER: "Who built {subject}?",
    Intent.LOCATION: "Where is {subject}?",
    Intent.OPENING_HOURS: "What are the opening hours{of}{days}?",
    Intent.OPENING_STATUS: "Is {subject} open{days}?",
    Intent.PRICE: "How much is the entrance ticket{for_}?",
    Intent.ACCESS: "How do I get {to}?",
    Intent.OVERVIEW: "Tell me about {subject}.",
}
"""English questions of each type; each is checked to have that type in ``question_analysis`` (tests)."""
DIMENSION_TEMPLATES: Final = {
    "height": "How tall is {subject}?",
    "length": "How long is {subject}?",
    "width": "How wide is {subject}?",
    "size": "How big is {subject}?",
    "weight": "How heavy is {subject}?",
}
WEEKDAYS_EN: Final = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")

Phrase = tuple[str, ...]


def fold(text: str) -> tuple[str, ...]:
    """The tokens matching runs on: NFKC, case-folded, accent- and Arabic-variant-folded, apostrophes and
    hyphens split (``qu'est-ce`` gives ``qu est ce``). Used for matching only, never shown."""
    split = _SPLIT.sub(" ", unicodedata.normalize("NFKC", text))
    return tuple(_WORD.findall(normalize_text(split)))


def plain_words(text: str) -> tuple[str, ...]:
    """The words of ``text`` case-folded with their accents kept (``está`` stays ``está``, the demonstrative
    ``esta`` stays ``esta``): used to recognise determiners, never shown."""
    return tuple(_WORD.findall(_SPLIT.sub(" ", unicodedata.normalize("NFKC", text)).casefold()))


@dataclass(frozen=True, slots=True)
class IntentRule:
    """Every group must be present; within a group any phrase will do."""

    groups: tuple[tuple[Phrase, ...], ...]


@dataclass(frozen=True, slots=True)
class LocaleLexicon:
    locale: Locale
    review: str
    intents: Mapping[Intent, tuple[IntentRule, ...]]
    fillers: frozenset[str]
    filler_phrases: tuple[Phrase, ...]
    """Fillers of several words (Arabic ``من فضلك``, *please*), understood wherever they stand."""
    weekdays: tuple[tuple[Phrase, ...], ...]
    """Seven entries, Monday first."""
    dimensions: Mapping[str, tuple[Phrase, ...]]
    names: Mapping[str, tuple[str, ...]]
    """Landmark id -> names in this language, as written (they extend the alias table for detection)."""
    prefixes: tuple[str, ...] = ()
    """Letters joined to the first word of a question-type phrasing (Arabic ``و``, ``ف``). The article is
    never one: ``الصف`` (*the queue*) is not ``صف`` (*describe*); a phrasing with the article lists it."""
    conjunctions: tuple[str, ...] = ()
    """Letters joined to any word, a name, a day, a dimension word or a filler (Arabic ``و``, ``ف``); the
    article is not one of them, so ``اليوم`` (*today*) is never ``يوم`` (*day*)."""
    coordinators: frozenset[str] = frozenset()
    """Words that join two questions or two subjects (``et``, ``y``, ``و``)."""
    generic_determiners: frozenset[str] = frozenset()
    """Words before a common noun, with accents (``les``, ``un``, ``una``): ``les sphinx``, ``un sphinx`` are
    not the Great Sphinx."""
    demonstratives: frozenset[str] = frozenset()
    """*This*, with accents (``ce``, ``esta``, ``هذا``): before a short name it points at a thing, not at the
    named landmark (``cette grande pyramide``); next to a day it names one date (``ce lundi``), not every
    Monday."""
    intent_fillers: Mapping[Intent, frozenset[str]] = field(default_factory=dict)
    """Words understood only in a question of that type: tense words (``été``, ``fue``, ``كان``) only where
    the English form keeps the tense, ticket nouns (``billet``, ``entrada``) only with a price word."""
    refused: tuple[Phrase, ...] = ()
    """Questions outside the closed list made of understood words (``d'où``: where something comes from): a
    question holding one is not understood."""
    interrogatives: frozenset[str] = frozenset()
    """Fillers that ask *which* or *how much* (``quel``, ``cuál``, ``ما``): not understood in a yes-or-no
    question, which they turn into another one (``¿Cuál está abierto?``, *which one is open?*)."""


@dataclass(frozen=True, slots=True)
class QuestionLexicon:
    version: str
    locales: Mapping[Locale, LocaleLexicon]
    english_starters: frozenset[str]
    """First words that mark a question written in English on a page in another language."""

    def name_aliases(self) -> tuple[Alias, ...]:
        return tuple(
            Alias(landmark_id, name, lexicon.locale.value, "question_lexicon")
            for lexicon in self.locales.values()
            for landmark_id, names in lexicon.names.items()
            for name in names
        )


@dataclass(frozen=True, slots=True)
class QuestionInterpretation:
    locale: Locale
    status: InterpretationStatus
    intent: Intent | None = None
    dimension: str | None = None
    weekdays: tuple[int, ...] = ()
    mentioned: tuple[str, ...] = ()
    """Landmark ids the question names (stable, language-independent)."""
    query: str | None = None
    """What the English pipeline is asked: the question itself, its English form, or ``None`` (overview)."""
    unrecognized: int = 0
    """Words of the question that are not understood (counted, never echoed)."""
    lexicon_version: str | None = None

    @property
    def usable(self) -> bool:
        return self.status in USABLE


@dataclass(slots=True)
class _Coverage:
    tokens: tuple[str, ...]
    plain: tuple[str, ...]
    """The same words with their accents (the folded words in a sentence where the two forms differ in
    number)."""
    sentences: tuple[int, ...]
    """The sentence of each word."""
    covered: set[int] = field(default_factory=set)
    blocked: set[int] = field(default_factory=set)
    """Positions of multi-word fillers: no phrasing is matched across them (``من فضلك`` holds ``من``)."""

    @classmethod
    def of(cls, question: str) -> _Coverage:
        tokens: list[str] = []
        plain: list[str] = []
        sentences: list[int] = []
        for number, part in enumerate(_SENTENCE_END.split(unicodedata.normalize("NFKC", question))):
            folded, kept = fold(part), plain_words(part)
            tokens.extend(folded)
            plain.extend(kept if len(kept) == len(folded) else folded)
            sentences.extend([number] * len(folded))
        return cls(tuple(tokens), tuple(plain), tuple(sentences))

    def find(self, phrase: Phrase, prefixes: Sequence[str]) -> list[range]:
        """Every occurrence of ``phrase`` (first word optionally prefixed by one of ``prefixes``)."""
        size = len(phrase)
        found: list[range] = []
        if not size:
            return found
        for start in range(len(self.tokens) - size + 1):
            first = self.tokens[start]
            if first != phrase[0] and not any(first == prefix + phrase[0] for prefix in prefixes):
                continue
            span = range(start, start + size)
            if self.tokens[start + 1 : start + size] == phrase[1:] and not self.blocked.intersection(span):
                found.append(span)
        return found

    def neighbour(
        self, index: int, step: int, skipped: Callable[[int], bool] = lambda _: False
    ) -> int | None:
        """The nearest word from ``index`` in direction ``step`` (-1 or 1) in the same sentence that is not
        ``skipped``."""
        sentence = self.sentences[index]
        index += step
        while 0 <= index < len(self.tokens) and self.sentences[index] == sentence:
            if not skipped(index):
                return index
            index += step
        return None

    def beside(self, span: range, words: frozenset[str]) -> tuple[bool, bool]:
        """Whether the word just before and the word just after ``span`` (same sentence) are among ``words``
        (compared with their accents)."""
        before, after = self.neighbour(span.start, -1), self.neighbour(span[-1], 1)
        return (
            before is not None and self.plain[before] in words,
            after is not None and self.plain[after] in words,
        )


class QuestionInterpreter:
    """Interprets questions with one lexicon over one landmark registry. ``aliases`` is the answer layer's
    alias table (English and Arabic names of every registry landmark); the lexicon's localized names extend
    it. ``english_names`` gives the registry's English name of every landmark (for the English question)."""

    def __init__(
        self, lexicon: QuestionLexicon, aliases: AliasTable, english_names: Mapping[str, str]
    ) -> None:
        self._lexicon = lexicon
        self._names = aliases.extend(lexicon.name_aliases())
        self._english_names = dict(english_names)
        unknown = sorted(
            {landmark_id for item in lexicon.locales.values() for landmark_id in item.names}
            - set(self._english_names)
        )
        if unknown:
            # fail closed: a name keyed by an id the registry does not know would be asked about by its id
            raise DomainError(f"the question lexicon names landmarks the registry does not hold: {unknown}")
        self._name_phrases: dict[str, tuple[Phrase, ...]] = {}
        self._name_starts = frozenset(
            phrase[0] for alias in self._names.aliases if (phrase := fold(alias.text))
        )

    @property
    def lexicon(self) -> QuestionLexicon:
        return self._lexicon

    def interpret(self, question: str | None, locale: Locale) -> QuestionInterpretation:
        version = self._lexicon.version
        if not question or not question.strip():
            return QuestionInterpretation(locale, InterpretationStatus.OVERVIEW, lexicon_version=version)
        if locale is SOURCE_LOCALE:
            return QuestionInterpretation(
                locale, InterpretationStatus.AS_ASKED, query=question, lexicon_version=version
            )
        lexicon = self._lexicon.locales.get(locale)
        tokens = fold(question)
        if lexicon is None or not tokens or len(tokens) > MAX_TOKENS:
            return QuestionInterpretation(
                locale, InterpretationStatus.NOT_UNDERSTOOD, unrecognized=len(tokens), lexicon_version=version
            )
        if tokens[0] in self._lexicon.english_starters and all(
            ch.isascii() for ch in question if ch.isalpha()
        ):
            # written in English (``What's this?`` too): used as written, before any phrasing of the page's
            # language can claim one of its words (``ticket``)
            return QuestionInterpretation(
                locale, InterpretationStatus.ENGLISH, query=question, lexicon_version=version
            )
        detached = self._detach(question, lexicon.conjunctions)
        coverage = _Coverage.of(detached)
        if any(coverage.find(item, lexicon.conjunctions) for item in lexicon.refused):
            # a question outside the closed list, made of words that are understood (``d'où est-il``)
            return self._not_understood(locale, coverage, lexicon, version)
        mentioned, named = self._mentions(detached, coverage, lexicon)
        for item in lexicon.filler_phrases:
            for span in coverage.find(item, ()):
                coverage.blocked.update(span)
                coverage.covered.update(span)
        intents = self._intents(lexicon, coverage)
        dimensions = self._marks(coverage, lexicon.dimensions.items(), lexicon.conjunctions)
        days = self._days(coverage, lexicon)
        if dimensions:
            intents[Intent.DIMENSION] = {index for spans in dimensions.values() for index in spans}
        chosen = self._resolve(intents)
        if not chosen:
            return self._not_understood(locale, coverage, lexicon, version)
        if (
            self._two_questions(intents, coverage, lexicon)
            or self._joined(named, coverage, lexicon)
            or len(chosen) > 1
            or len(dimensions) > 1
            or len(mentioned) > 1
        ):
            return QuestionInterpretation(
                locale, InterpretationStatus.AMBIGUOUS, mentioned=mentioned, lexicon_version=version
            )
        intent = chosen[0]
        # The chosen type's phrasings are understood, and so are those it subsumes, generic request
        # phrasings (``tell me``, ``what is``) that were set aside in its favour, and the words understood
        # only in a question of this type.
        for name in (intent, *SUBSUMES.get(intent, ()), *WEAK_INTENTS):
            coverage.covered |= intents.get(name, set())
        own = lexicon.intent_fillers.get(intent, frozenset())
        coverage.covered |= {index for index, token in enumerate(coverage.tokens) if token in own}
        if intent in DAY_INTENTS:
            coverage.covered |= {index for spans in days.values() for index in spans}
        left = self._uncovered(coverage, lexicon, yes_no=intent in YES_NO_INTENTS)
        if left:
            return QuestionInterpretation(
                locale,
                InterpretationStatus.NOT_UNDERSTOOD,
                mentioned=mentioned,
                unrecognized=left,
                lexicon_version=version,
            )
        weekdays = tuple(sorted(days)) if intent in DAY_INTENTS else ()
        dimension = next(iter(dimensions)) if intent is Intent.DIMENSION else None
        return QuestionInterpretation(
            locale,
            InterpretationStatus.INTERPRETED,
            intent=intent,
            dimension=dimension,
            weekdays=weekdays,
            mentioned=mentioned,
            query=self.english_question(intent, dimension, weekdays, mentioned[0] if mentioned else None),
            lexicon_version=version,
        )

    def english_question(
        self, intent: Intent, dimension: str | None, weekdays: Sequence[int], landmark_id: str | None
    ) -> str | None:
        """The fixed English question of a type (``None`` for an overview of the photograph's landmark). An
        overview that names a landmark asks about that landmark, so that one named after another is refused
        by the English answer layer as an English question would be."""
        name = self._english_names.get(landmark_id, landmark_id) if landmark_id else None
        if intent is Intent.OVERVIEW and name is None:
            return None
        subject = f"the {name}" if name else _SUBJECT_IT
        days = ""
        if weekdays:
            listed = [WEEKDAYS_EN[day] for day in weekdays]
            days = " on " + (listed[0] if len(listed) == 1 else ", ".join(listed[:-1]) + " and " + listed[-1])
        if intent is Intent.DIMENSION:
            return DIMENSION_TEMPLATES[dimension or "size"].format(subject=subject)
        return QUERY_TEMPLATES[intent].format(
            subject=subject,
            days=days,
            of=f" of {subject}" if name else "",
            for_=f" for {subject}" if name else "",
            to=f"to {subject}" if name else "there",
        )

    # --- matching ---------------------------------------------------------------------------------------

    def _mentions(
        self, question: str, coverage: _Coverage, lexicon: LocaleLexicon
    ) -> tuple[tuple[str, ...], tuple[range, ...]]:
        """Landmarks the question names, and where; their names are marked as understood. A name found only
        inside a longer name of another landmark (``Abou Simbel`` in ``Petit Temple d'Abou Simbel``) is that
        one; a short name after a determiner (``les sphinx``, ``un sphinx``, ``cette grande pyramide``) is a
        common noun or a thing pointed at, not a landmark, and stays not understood."""
        determiners = lexicon.generic_determiners | lexicon.demonstratives
        spans = {
            landmark_id: [
                span
                for phrase in self._phrases_of(landmark_id)
                for span in coverage.find(phrase, ())
                if not (len(span) <= GENERIC_NAME_TOKENS and coverage.beside(span, determiners)[0])
            ]
            for landmark_id in sorted(self._names.detect(question))
        }
        spans = {landmark_id: found for landmark_id, found in spans.items() if found}
        kept: list[str] = []
        for landmark_id, own in spans.items():
            others = [span for other, found in spans.items() if other != landmark_id for span in found]
            inside = all(
                any(o.start <= s.start and s.stop <= o.stop and len(o) > len(s) for o in others) for s in own
            )
            if not inside:
                kept.append(landmark_id)
        for found in spans.values():
            for span in found:
                coverage.covered.update(span)
        return tuple(kept), tuple(span for landmark_id in kept for span in spans[landmark_id])

    def _phrases_of(self, landmark_id: str) -> tuple[Phrase, ...]:
        cached = self._name_phrases.get(landmark_id)
        if cached is None:
            folded = {fold(name) for name in self._names.for_landmark(landmark_id)}
            cached = tuple(sorted((phrase for phrase in folded if phrase), key=len, reverse=True))
            self._name_phrases[landmark_id] = cached
        return cached

    def _detach(self, question: str, conjunctions: Sequence[str]) -> str:
        """The question with a joined conjunction split from a word that begins a landmark name (Arabic
        ``ومعبد الكرنك`` becomes ``و معبد الكرنك``), so that the name is found. Other words, and the article
        ``ال``, are left alone."""
        if not conjunctions:
            return question
        words = question.split()
        for index, word in enumerate(words):
            for prefix in sorted(conjunctions, key=len, reverse=True):
                folded = fold(word)
                if (
                    len(folded) == 1
                    and folded[0].startswith(prefix)
                    and folded[0][len(prefix) :] in self._name_starts
                ):
                    words[index] = word[: len(prefix)] + " " + word[len(prefix) :]
                    break
        return " ".join(words)

    @staticmethod
    def _intents(lexicon: LocaleLexicon, coverage: _Coverage) -> dict[Intent, set[int]]:
        """Intents with a matching rule, each with the token positions covered by any of its phrasings (a
        synonym from another of its rules counts: ``dans quelle ville se trouve``)."""
        matched: dict[Intent, set[int]] = {}
        for intent, rules in lexicon.intents.items():
            if not any(QuestionInterpreter._satisfied(rule, lexicon, coverage) for rule in rules):
                continue
            matched[intent] = {
                index
                for rule in rules
                for group in rule.groups
                for phrase in group
                for span in coverage.find(phrase, lexicon.prefixes)
                for index in span
            }
        return matched

    @staticmethod
    def _satisfied(rule: IntentRule, lexicon: LocaleLexicon, coverage: _Coverage) -> bool:
        """Each group of the rule is found on words of its own, all in one sentence: ``quelle date`` is not
        both ``quelle date`` and ``date``, and ``Quelle heure est-il ? Ouvert ?`` is not one hours
        question."""
        found = [
            [span for phrase in group for span in coverage.find(phrase, lexicon.prefixes)]
            for group in rule.groups
        ]
        for choice in itertools.product(*found):
            words = [index for span in choice for index in span]
            if len(set(words)) == len(words) and len({coverage.sentences[index] for index in words}) == 1:
                return True
        return False

    @staticmethod
    def _days(coverage: _Coverage, lexicon: LocaleLexicon) -> dict[int, set[int]]:
        """Days of the week; a day next to a demonstrative (``ce lundi``, ``الجمعة هذه``) is one date, not
        every such day, and stays not understood."""
        found: dict[int, set[int]] = {}
        for day, phrases in enumerate(lexicon.weekdays):
            for phrase in phrases:
                for span in coverage.find(phrase, lexicon.conjunctions):
                    if not any(coverage.beside(span, lexicon.demonstratives)):
                        found.setdefault(day, set()).update(span)
        return found

    @staticmethod
    def _marks(
        coverage: _Coverage, entries: Iterable[tuple[_K, Sequence[Phrase]]], prefixes: Sequence[str]
    ) -> dict[_K, set[int]]:
        found: dict[_K, set[int]] = {}
        for key, phrases in entries:
            for phrase in phrases:
                for span in coverage.find(phrase, prefixes):
                    found.setdefault(key, set()).update(span)
        return found

    @staticmethod
    def _resolve(intents: Mapping[Intent, set[int]]) -> list[Intent]:
        chosen = set(intents)
        if chosen - WEAK_INTENTS:
            chosen -= WEAK_INTENTS
        for wider, narrower in SUBSUMES.items():
            if wider in chosen:
                chosen -= narrower
        if chosen == {Intent.OVERVIEW, Intent.DEFINITION}:
            chosen = {Intent.DEFINITION}
        return sorted(chosen)

    @staticmethod
    def _two_questions(
        intents: Mapping[Intent, set[int]], coverage: _Coverage, lexicon: LocaleLexicon
    ) -> bool:
        """A generic request (``qu'est-ce que c'est``) and a specific question joined by a coordinator
        (``et quand a-t-il été construit``) or asked in a sentence of their own (``C'est quoi ? Quand a-t-il
        été construit ?``) are two questions, not one."""
        weak = {index for intent in WEAK_INTENTS & set(intents) for index in intents[intent]}
        strong = {index for intent in set(intents) - WEAK_INTENTS for index in intents[intent]}
        if not weak or not strong:
            return False
        if {coverage.sentences[index] for index in weak} - {coverage.sentences[index] for index in strong}:
            return True
        low, high = min(weak | strong), max(weak | strong)
        return any(
            low < index < high and QuestionInterpreter._coordinator(token, lexicon)
            for index, token in enumerate(coverage.tokens)
        )

    @staticmethod
    def _joined(spans: Sequence[range], coverage: _Coverage, lexicon: LocaleLexicon) -> bool:
        """A name joined by a coordinator to something else (``ce monument et le Sphinx``, ``le Sphinx et ce
        monument``, ``هذا وأبو الهول``): the question is about two things. A coordinator that opens the
        sentence (``Et le Sphinx ?``) joins it to what was asked before, not to another subject."""

        def skipped(index: int) -> bool:
            token = coverage.tokens[index]
            return token in lexicon.fillers and token not in lexicon.coordinators

        def coordinator(index: int | None) -> bool:
            return index is not None and QuestionInterpreter._coordinator(coverage.tokens[index], lexicon)

        for span in spans:
            left = coverage.neighbour(span.start, -1, skipped)
            if coordinator(left) and left is not None and coverage.neighbour(left, -1, skipped) is not None:
                return True
            if coordinator(coverage.neighbour(span[-1], 1, skipped)):
                return True
        return False

    @staticmethod
    def _coordinator(token: str, lexicon: LocaleLexicon) -> bool:
        if token in lexicon.coordinators:
            return True
        known = lexicon.fillers | {
            phrase[0]
            for rules in lexicon.intents.values()
            for rule in rules
            for group in rule.groups
            for phrase in group
        }
        return token not in known and any(
            token.startswith(letter) and token[len(letter) :] in known for letter in lexicon.conjunctions
        )

    @staticmethod
    def _uncovered(coverage: _Coverage, lexicon: LocaleLexicon, *, yes_no: bool = False) -> int:
        fillers = lexicon.fillers - lexicon.interrogatives if yes_no else lexicon.fillers
        conjunctions = lexicon.conjunctions
        left = 0
        for index, token in enumerate(coverage.tokens):
            if index in coverage.covered or token in fillers or token in conjunctions:
                continue
            if any(token.startswith(letter) and token[len(letter) :] in fillers for letter in conjunctions):
                continue
            left += 1
        return left

    def _not_understood(
        self, locale: Locale, coverage: _Coverage, lexicon: LocaleLexicon, version: str
    ) -> QuestionInterpretation:
        return QuestionInterpretation(
            locale,
            InterpretationStatus.NOT_UNDERSTOOD,
            unrecognized=max(1, self._uncovered(coverage, lexicon)),
            lexicon_version=version,
        )


# --- the lexicon as data ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LexiconIssue:
    locale: str
    where: str
    problem: str

    def render(self) -> str:
        return f"{self.locale} {self.where}: {self.problem}"


def phrase(text: str) -> Phrase:
    return fold(text)


def check_lexicon(lexicon: QuestionLexicon, landmark_ids: Iterable[str]) -> list[LexiconIssue]:
    """Every defect of the lexicon: each language other than English covers every question type, every
    dimension and the seven days, names every given landmark, and holds only phrasings that fold to words."""
    issues: list[LexiconIssue] = []
    wanted = sorted(set(landmark_ids))
    for locale in Locale:
        if locale is SOURCE_LOCALE:
            continue
        lexicon_of = lexicon.locales.get(locale)
        if lexicon_of is None:
            issues.append(LexiconIssue(locale.value, "-", "missing"))
            continue
        if lexicon_of.review not in REVIEW_STATES:
            issues.append(LexiconIssue(locale.value, "review", "must be draft or reviewed"))
        for intent in Intent:
            if intent is Intent.DIMENSION:
                continue
            if not lexicon_of.intents.get(intent):
                issues.append(LexiconIssue(locale.value, intent.value, "no phrasing"))
        for dimension in DIMENSIONS:
            if not lexicon_of.dimensions.get(dimension):
                issues.append(LexiconIssue(locale.value, f"dimension.{dimension}", "no phrasing"))
        if len(lexicon_of.weekdays) != len(WEEKDAYS_EN) or not all(lexicon_of.weekdays):
            issues.append(LexiconIssue(locale.value, "weekdays", "seven days, each with a name"))
        for landmark_id in wanted:
            if not lexicon_of.names.get(landmark_id):
                issues.append(LexiconIssue(locale.value, f"names.{landmark_id}", "no name"))
        phrases = [
            *(
                p
                for rules in lexicon_of.intents.values()
                for rule in rules
                for group in rule.groups
                for p in group
            ),
            *(p for day in lexicon_of.weekdays for p in day),
            *(p for options in lexicon_of.dimensions.values() for p in options),
        ]
        for item in phrases:
            if not item or len(item) > MAX_PHRASE_TOKENS:
                issues.append(LexiconIssue(locale.value, " ".join(item) or "-", "empty or too long phrasing"))
        for intent, rules in lexicon_of.intents.items():
            if intent in WEAK_INTENTS:
                continue  # ``qu'est-ce que c'est`` is made of filler words and is meant to be
            for rule in rules:
                if all(any(set(item) <= lexicon_of.fillers for item in group) for group in rule.groups):
                    issues.append(
                        LexiconIssue(locale.value, intent.value, "a rule that filler words alone satisfy")
                    )
        own_words = (
            lexicon_of.fillers
            | {item[0] for item in phrases}
            | {word for words in lexicon_of.intent_fillers.values() for word in words}
        )
        for word in sorted(lexicon.english_starters & own_words):
            # a question in this language that begins with it would be read as English (``Describe ...``)
            issues.append(
                LexiconIssue(locale.value, word, "an English starter that is a word of this language")
            )
    return issues
