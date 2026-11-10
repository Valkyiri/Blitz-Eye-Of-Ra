"""What a question asks for, and what kind of statement a sentence makes (Milestone 8 brief §3 and §4).

A question is analysed with transparent rules into a ``QuestionProfile``: an intent, the kinds of answer it
expects (a date, a measure, an amount of money, a clock time, a place, a person, a number), the terms an
answering sentence has to contain, and whether it asks for time-sensitive or live information. The same
module recognises those kinds of expression in a source sentence. Nothing here decides that a sentence is
true; it decides whether a sentence is *the kind of statement* that could answer the question, which is what
lets the answer layer abstain instead of quoting a passage that merely shares vocabulary with it.

Matching is lexical with a small suffix stemmer and a handful of synonym groups for the questions tourists
ask most (built, located, tall). Lexical gaps therefore become abstentions, never invented answers.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.safety import INSTRUCTION_LIKE, text_risks
from eye_of_ra.domain.text_normalization import STOPWORDS, normalize_text, stem_english


class QuestionIntent(StrEnum):
    OVERVIEW = "overview"
    DEFINITION = "definition"
    LOCATION = "location"
    BUILD_DATE = "build_date"
    BUILDER = "builder"
    DIMENSION = "dimension"
    OPENING_HOURS = "opening_hours"
    OPENING_STATUS = "opening_status"
    """``Is it open (on Fridays)?``: whether, not at what time; a clock time alone does not answer it."""
    PRICE = "price"
    ACCESS = "access"
    GENERAL = "general"


class AnswerType(StrEnum):
    DATE = "date"
    PERSON = "person"
    MEASURE = "measure"
    NUMBER = "number"
    MONEY = "money"
    CLOCK_TIME = "clock_time"
    PLACE = "place"


@dataclass(frozen=True, slots=True)
class QuestionProfile:
    """Rule-derived description of one question about one identified landmark."""

    intent: QuestionIntent
    answer_types: tuple[AnswerType, ...] = ()
    required_terms: tuple[str, ...] = ()
    """Stems an answering sentence has to contain (a share of them when there are three or more)."""
    entity_terms: tuple[str, ...] = ()
    """The required terms that were written as names or numbers in the question (its premise)."""
    entity_names: tuple[str, ...] = ()
    """The entity terms as the question wrote them (letters and digits only), aligned with the terms."""
    soft_terms: tuple[str, ...] = ()
    """Words of the landmark's own names left in the question (``Hatshepsut`` under her temple)."""
    cue_groups: tuple[frozenset[str], ...] = ()
    """Synonym groups of which an answering sentence needs one member each (built / constructed / carved)."""
    dimensions: tuple[str, ...] = ()
    time_sensitive: bool = False
    live_required: bool = False
    instruction_like: bool = False
    comparison: bool = False
    names_identified: bool = False
    other_landmark_ids: tuple[str, ...] = ()
    wants_definition: bool = False
    """``What is X?`` / ``Who was X?``: a sentence that defines X is preferred to one that mentions it."""
    wants_agent: bool = False
    """``Who built it?``: the sentence has to name who did it (``by Sultan ...``, ``Thutmose IV erected``)."""
    agent_terms: tuple[str, ...] = ()
    """``Who excavated it?``: stems of the verb whose doer is asked for (empty for builder questions, which
    use the build synonym group)."""
    wants_reason: bool = False
    """``Why ...?``: a statement that gives a reason is preferred, and only such a statement is added as a
    second one."""
    weekdays: tuple[int, ...] = ()
    """Days of the week a visitor question is conditioned on (0 = Monday): ``open on Fridays?``."""
    wants_schedule: bool = False
    """The question asks which days something holds (``which days``, ``every day``, ``at weekends``)."""
    condition_terms: tuple[str, ...] = ()
    """Other time conditions of a visitor question (a month, a season, a holiday, a time of day). A
    statement answers the question only if it states that condition itself; unlike a premise, a condition
    is never set aside."""
    counted_word: str | None = None
    """``How many blocks ...?``: the word that names what is counted, as the question wrote it. The number
    in an answering sentence has to count this, not another word of the question."""

    @property
    def counted_terms(self) -> tuple[str, ...]:
        """The stems a number has to count for a *how many* question: the counted word when the question
        names one, otherwise any of its terms."""
        return (match_stem(self.counted_word),) if self.counted_word else self.required_terms

    @property
    def conditioned(self) -> bool:
        return bool(self.weekdays or self.wants_schedule or self.condition_terms)

    @property
    def quantity(self) -> bool:
        """The question asks for a count, a measure or an amount: a value that differs between a monument
        and the site or group it belongs to."""
        return self.intent in {QuestionIntent.DIMENSION, QuestionIntent.PRICE} or bool(
            {AnswerType.NUMBER, AnswerType.MEASURE, AnswerType.MONEY} & set(self.answer_types)
        )

    @property
    def defines_entity(self) -> bool:
        """``Who was Hatshepsut?`` under the Temple of Hatshepsut: a definition of a named entity that shares
        its name with the landmark, so only soft terms are left."""
        return self.intent is QuestionIntent.DEFINITION and not self.required_terms and bool(self.soft_terms)

    def entity_name(self, term: str) -> str:
        """The question's own spelling of an entity term, for a notice that has to name it."""
        for stem, name in zip(self.entity_terms, self.entity_names, strict=False):
            if stem == term:
                return name
        return term


# --- stems --------------------------------------------------------------------------------------------------

_WORD: Final = re.compile(r"\w+", re.UNICODE)
_MIN_STRIP_BASE: Final = 3
_MIN_PREFIX_CHARS: Final = 5
_MIN_COMPOUND_TAIL: Final = 3
_MIN_ATE_STEM: Final = 6
_SUFFIXES: Final = ("ations", "ation", "ings", "ing", "ions", "ion", "ed", "ly")
_IRREGULAR: Final = {
    "built": "build",
    "builder": "build",
    "goddess": "god",
    "goddesse": "god",
    "made": "make",
    "dug": "dig",
    "began": "begin",
    "begun": "begin",
    "stood": "stand",
    "lay": "lie",
    "lain": "lie",
    "led": "lead",
    "held": "hold",
    "took": "take",
    "taken": "take",
    "gave": "give",
    "given": "give",
    "came": "come",
    "wrote": "write",
    "written": "write",
    "found": "find",
    "rose": "rise",
    "risen": "rise",
    "fell": "fall",
    "fallen": "fall",
    "taller": "tall",
    "tallest": "tall",
    "higher": "high",
    "highest": "high",
    "longer": "long",
    "longest": "long",
    "wider": "wide",
    "widest": "wide",
    "older": "old",
    "oldest": "old",
    "bigger": "big",
    "biggest": "big",
    "larger": "large",
    "largest": "large",
    "destruction": "destroy",
    "construction": "construct",
    "inception": "incept",
    "weight": "weigh",
    "height": "high",
    "length": "long",
    "width": "wide",
}
_NOT_VERB_FORMS: Final = frozenset({"building", "ceiling", "wedding", "morning", "evening"})
"""Nouns that only look like verb forms; stemming ``building`` to ``build`` would make every "building in
Alexandria" a statement about who built something."""


def match_stem(token: str) -> str:
    """Stem used only for sentence matching: plural, a few irregular forms, one common suffix, a final ``e``
    and a final ``-at`` (``relocated``, ``relocation`` and ``relocate`` all become ``reloc``)."""
    token = stem_english(token)
    if token in _IRREGULAR:
        return _IRREGULAR[token]
    if not token.isascii() or not token.isalpha() or token in _NOT_VERB_FORMS:
        return token
    for suffix in _SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= _MIN_STRIP_BASE:
            token = token[: -len(suffix)]
            break
    if len(token) > _MIN_STRIP_BASE and token.endswith("e"):
        token = token[:-1]
    if len(token) >= _MIN_ATE_STEM and token.endswith("at"):
        token = token[:-2]
    return _IRREGULAR.get(token, token)


def _stems(words: str) -> frozenset[str]:
    return frozenset(match_stem(word) for word in words.split())


def content_stems(text: str) -> list[str]:
    """Match stems of the content words of ``text`` (stopwords removed, order kept)."""
    normalized = normalize_text(text).replace("'", "")
    return [match_stem(token) for token in _WORD.findall(normalized) if token not in STOPWORDS]


def covers(term: str, stems: Iterable[str]) -> bool:
    """A sentence covers a term when it has the same stem, or a compound word that starts with it and adds
    at least three letters to the stem (``cannon`` in ``cannonfire``, not ``architect`` in ``architecture``,
    whose stem adds two)."""
    pool = stems if isinstance(stems, (set, frozenset)) else set(stems)
    if term in pool:
        return True
    if len(term) < _MIN_PREFIX_CHARS:
        return False
    for stem in pool:
        tail = stem[len(term) :] if stem.startswith(term) else ""
        if len(tail) >= _MIN_COMPOUND_TAIL and tail not in _DERIVATIONAL_TAILS:
            return True
    return False


_DERIVATIONAL_TAILS: Final = frozenset(
    [
        "ing",
        "ings",
        "ers",
        "ural",
        "ure",
        "ical",
        "ous",
        "ive",
        "ist",
        "ists",
        "ism",
        "ity",
        "ary",
        "ian",
        "ians",
        "ful",
        "ness",
        "ment",
        "ments",
        "able",
        "ible",
    ]
)
"""Word endings that make a different word rather than a compound: ``building`` is not ``build`` + a second
word, ``architectural`` is not ``architect`` + one."""


SYNONYM_GROUPS: Final = tuple(
    frozenset(match_stem(word) for word in words.split())
    for words in (
        "excavate dig unearth uncover",
        "restore renovate repair rebuild reconstruct conserve",
        "destroy damage demolish ruin collapse",
        "relocate move transfer dismantle",
        "discover rediscover find",
        "dedicate devote honour honor",
    )
)
"""General history and travel vocabulary: a question term is also covered by another member of its group."""


def synonyms(term: str) -> frozenset[str]:
    """The term together with the members of its synonym group, if it has one."""
    members = {term}
    for group in SYNONYM_GROUPS:
        if term in group:
            members |= group
    return frozenset(members)


def term_covered(term: str, stems: Iterable[str]) -> bool:
    """A required term is covered by the same stem, by a compound that starts with it, or by a member of
    its synonym group."""
    pool = stems if isinstance(stems, (set, frozenset)) else set(stems)
    return any(covers(member, pool) for member in synonyms(term))


def required_count(total: int) -> int:
    """How many of ``total`` required terms a sentence has to cover: all of one or two, 60 % of more."""
    if total < _MANY_TERMS:
        return total
    return -(-total * 6 // 10)  # ceil(0.6 * total) in integers


_MANY_TERMS: Final = 3

# --- vocabulary ---------------------------------------------------------------------------------------------

_GENERIC_STEMS: Final = _stems(
    "tell me about please describe explain know information info detail fact thing happen happened do get "
    "see say said any some much many also exactly actually really just only according different source "
    "one use call name known today now currently current present right moment like look kind type sort "
    "part monument site place landmark building structure photo photograph picture image shown show "
    "inside outside near next front behind between during before after around across along within "
    "under over above below through toward towards upon off out up down here there still ever first "
    "without her his she he him hers our we us my mine myself believe believed think thought consider "
    "considered suppose supposed time times year years date dates stand stands stood lie lies way"
)
_ARABIC_GENERIC: Final = frozenset({"يقع", "تقع", "بني", "بنيت", "يوجد", "توجد"})

BUILD_CUES: Final = _stems(
    "built constructed erected created carved commissioned inception sculpted established construction"
)
LOCATION_CUES: Final = _stems("located situated lies location")
_VISITOR_INTENT_STEMS: Final = _stems(
    "open opening opens hours close closes closing time visit visiting price prices cost costs ticket "
    "tickets fee fees admission charge entrance entry pay buy"
)
_DIMENSION_WORDS: Final = {
    match_stem(word): name
    for word, name in (
        ("high", "height"),
        ("tall", "height"),
        ("height", "height"),
        ("long", "length"),
        ("length", "length"),
        ("wide", "width"),
        ("width", "width"),
        ("weigh", "weight"),
        ("weight", "weight"),
        ("heavy", "weight"),
        ("far", "distance"),
        ("distance", "distance"),
        ("big", "size"),
        ("large", "size"),
        ("size", "size"),
        ("dimensions", "size"),
    )
}

_HOURS: Final = re.compile(
    r"\b(opening\s+(hours?|times?)|closing\s+time|visiting\s+hours?|what\s+time|hours\b|"
    r"when\s+(does|do|is|are|will)\b.{0,60}\b(open|opens|close|closes|closed))",
    re.IGNORECASE,
)
_PRICE: Final = re.compile(
    r"\b(price|prices|cost|costs|fee|fees|admission|charge|charges|"
    r"how\s+much\s+(is|are|does|do|would|will)\b(?!.{0,40}\b(higher|taller|longer|wider|bigger|larger|older)\b))",
    re.IGNORECASE,
)
_ACCESS: Final = re.compile(
    r"\b(how\s+(do|can|should|would)\s+(i|we|you|one)\s+(get|reach|travel|go|come|arrive)|"
    r"how\s+to\s+(get|reach|travel|go)|by\s+(bus|train|car|taxi|plane|boat|metro|tram|public\s+transport)|"
    r"(can|may|could|should|must)\s+(i|we)\b|do\s+(i|we)\s+(need|have)\b|is\s+it\s+(possible|allowed|safe)|"
    r"best\s+time\s+(of\s+\w+\s+)?to\s+visit|which\s+gate|where\s+do\s+(buses|taxis|microbuses)|"
    r"(is|are)\b.{0,40}\b(open|closed)\b)",
    re.IGNORECASE,
)
_LIVE: Final = re.compile(
    r"\b(today|tonight|tomorrow|right\s+now|at\s+the\s+moment|currently|this\s+(week|weekend|month|year|morning|"
    r"afternoon|evening)|now\b|latest|live\b|weather|forecast|crowded|queue|waiting\s+time|"
    r"current(ly)?\b|still\s+open|open\s+now)",
    re.IGNORECASE,
)
_COMPARISON: Final = re.compile(
    r"\b(older|newer|bigger|larger|smaller|taller|higher|longer|wider|shorter|better|"
    r"more\s+\w+|less\s+\w+)\b.{0,80}\bthan\b|"
    r"\b(compare[ds]?|comparison|difference\s+between|versus|vs\.?)\b|\bwhich\s+is\s+(the\s+)?(older|bigger|"
    r"larger|taller|higher|longer)\b",
    re.IGNORECASE,
)
_WHEN: Final = re.compile(
    r"\b(when|what\s+year|which\s+year|which\s+century|what\s+century|since\s+when|how\s+old|"
    r"what\s+date|which\s+dates?|on\s+which\s+dates?|how\s+long\s+ago)\b|(^|\s)متي(\s|$)",
    re.IGNORECASE,
)
_WHO: Final = re.compile(
    r"\b(who|whom|whose|which\s+(pharaoh|king|queen|sultan|ruler|architect))\b", re.IGNORECASE
)
_WHERE: Final = re.compile(
    r"\b(where|which\s+(city|town|country|governorate|region|island|bank))\b|(^|\s)اين(\s|$)", re.IGNORECASE
)
_HOW_MANY: Final = re.compile(r"\bhow\s+many\b", re.IGNORECASE)
_HOW_MANY_OF: Final = re.compile(r"\bhow\s+many\s+([a-z][a-z-]+)", re.IGNORECASE)
_DIMENSION: Final = re.compile(
    r"\bhow\s+(tall|high|long|wide|big|large|heavy|far|deep|much\s+(higher|taller|longer|wider))\b|"
    r"\b(height|length|width|size|dimensions?|weigh|weighs|weight|distance)\b",
    re.IGNORECASE,
)
_DEFINITION: Final = re.compile(
    r"^\s*(what|who)\s+(is|are|was|were)\b|^\s*(tell\s+me\s+about|describe|what\s+about)\b|"
    r"^\s*what\s+(kind|type|sort)\s+of\b|^\s*what\s+am\s+i\s+looking\s+at\b|"
    r"^\s*(ما\s+هو|ما\s+هي|من\s+هو|من\s+هي)(\s|$)",
    re.IGNORECASE,
)
_ARABIC_BUILDER: Final = re.compile(r"(^|\s)من\s+(بني|بنت)(\s|$)")
_ARABIC_BUILD: Final = re.compile(r"(^|\s)(بني|بنيت|تاسس|انشي)(\s|$)")
_STATUS: Final = re.compile(
    r"\b(is|are|was|were|will)\b.{0,60}\b(open|opened|closed|reopened)\b", re.IGNORECASE
)
_WHO_VERB: Final = re.compile(
    r"\bwho\s+(?:first\s+|originally\s+|actually\s+|really\s+)?"
    r"(?!is\b|was\b|are\b|were\b|am\b|has\b|have\b|had\b|did\b|do\b|does\b|can\b|will\b|would\b)(\w+)",
    re.IGNORECASE,
)
_WHY: Final = re.compile(r"\b(why|what\s+for|for\s+what\s+reason|how\s+come)\b", re.IGNORECASE)
_WEEKDAY_NAMES: Final = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_WEEKDAY_WORD: Final = re.compile(rf"\b({'|'.join(_WEEKDAY_NAMES)})s?\b", re.IGNORECASE)
_SCHEDULE_QUESTION: Final = re.compile(
    r"\b(weekends?|weekdays?|every\s+day|daily|days\s+of\s+the\s+week|(which|what)\s+days?|"
    r"seven\s+days|7\s+days)\b",
    re.IGNORECASE,
)
_CONDITION_WORDS: Final = frozenset(
    [
        "january",
        "february",
        "march",
        "april",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
        "winter",
        "summer",
        "spring",
        "autumn",
        "ramadan",
        "eid",
        "christmas",
        "easter",
        "holiday",
        "holidays",
        "night",
        "nights",
        "evening",
        "evenings",
        "sunrise",
        "sunset",
        "dawn",
        "dusk",
        "noon",
        "midnight",
    ]
)
_DURATION: Final = re.compile(
    r"\bhow\s+long\s+(did|does|do|was|were|will|has|have)\b.{0,60}\b(take|last|took|lasted)\b|"
    r"\bhow\s+long\s+ago\b",
    re.IGNORECASE,
)
_UPPERCASE_WORD: Final = re.compile(r"\b[A-Z][\w'’-]*")


def analyse_question(question: str | None, landmark_id: str, aliases: AliasTable | None) -> QuestionProfile:
    """Rule-based profile of ``question`` for an image identified as ``landmark_id``."""
    if not question:
        return QuestionProfile(QuestionIntent.OVERVIEW)
    normalized = normalize_text(question).replace("'", "")
    detected = aliases.detect(question) if aliases is not None else frozenset()
    names_identified = landmark_id in detected
    remainder = aliases.without_mentions(question, landmark_id) if aliases is not None else normalized
    own_stems = landmark_stems(landmark_id, aliases)
    capitalised = _capitalised_stems(question)

    required: list[str] = []
    soft: list[str] = []
    for token in _WORD.findall(remainder):
        if token in STOPWORDS or token in _ARABIC_GENERIC:
            continue
        stem = match_stem(token)
        if stem in _GENERIC_STEMS:
            continue
        if stem in own_stems:
            if stem not in soft:
                soft.append(stem)
        elif stem not in required:
            required.append(stem)

    answer_types: list[AnswerType] = []
    cue_groups: list[frozenset[str]] = []
    dimensions: list[str] = []
    intent = QuestionIntent.GENERAL
    has_build = bool(set(required) & BUILD_CUES) or bool(_ARABIC_BUILD.search(normalized))
    access = bool(_ACCESS.search(question))
    status = bool(_STATUS.search(question))

    if _HOURS.search(question):
        intent = QuestionIntent.OPENING_HOURS
        answer_types.append(AnswerType.CLOCK_TIME)
    elif _PRICE.search(question):
        intent = QuestionIntent.PRICE
        answer_types.append(AnswerType.MONEY)
    elif _DIMENSION.search(question) and not _DURATION.search(question):
        intent = QuestionIntent.DIMENSION
        answer_types.append(AnswerType.MEASURE)
        for stem in content_stems(question):
            name = _DIMENSION_WORDS.get(stem)
            if name and name not in dimensions:
                dimensions.append(name)
    elif _HOW_MANY.search(question):
        answer_types.append(AnswerType.NUMBER)
    if intent is QuestionIntent.GENERAL:
        when = bool(_WHEN.search(normalized))
        who = bool(_WHO.search(normalized))
        where = bool(_WHERE.search(normalized)) and not access
        if _ARABIC_BUILDER.search(normalized):
            who, has_build = True, True
        if when:
            answer_types.extend((AnswerType.DATE, AnswerType.CLOCK_TIME))
        if who:
            answer_types.append(AnswerType.PERSON)
        if where:
            answer_types.append(AnswerType.PLACE)
        if has_build and (when or who):
            intent = QuestionIntent.BUILDER if who else QuestionIntent.BUILD_DATE
        elif where:
            intent = QuestionIntent.LOCATION
        elif status:
            intent = QuestionIntent.OPENING_STATUS
        elif access:
            intent = QuestionIntent.ACCESS
        elif _DEFINITION.search(normalized) and not required:
            intent = QuestionIntent.DEFINITION
    if has_build:
        cue_groups.append(BUILD_CUES)
        required = [stem for stem in required if stem not in BUILD_CUES]
    if intent is QuestionIntent.LOCATION:
        required = [stem for stem in required if stem not in LOCATION_CUES]
    if intent is QuestionIntent.DIMENSION:
        required = [stem for stem in required if stem not in _DIMENSION_WORDS]
    if intent in {QuestionIntent.OPENING_HOURS, QuestionIntent.PRICE}:
        required = [stem for stem in required if stem not in _VISITOR_INTENT_STEMS]
    if intent is QuestionIntent.OPENING_STATUS:
        # "Is it open (to the public)?": what answers it is a statement of opening, checked as such.
        required = [stem for stem in required if stem not in _STATUS_STEMS]

    live = bool(_LIVE.search(question))
    time_sensitive = live or intent in VISITOR_INTENTS
    weekdays: tuple[int, ...] = ()
    wants_schedule = False
    condition_terms: tuple[str, ...] = ()
    if intent in VISITOR_INTENTS:
        # A day, a month or a holiday in a visitor question is a condition the evidence has to state, not
        # a premise that may be set aside and not a search term that may be covered by 60 % of the others.
        weekdays = tuple(
            sorted(
                {_WEEKDAY_NAMES.index(found.group(1).lower()) for found in _WEEKDAY_WORD.finditer(question)}
            )
        )
        wants_schedule = bool(_SCHEDULE_QUESTION.search(question))
        day_stems = {match_stem(name) for name in _WEEKDAY_NAMES} | _SCHEDULE_STEMS
        named = [token for token in _WORD.findall(normalized) if token in _CONDITION_WORDS]
        condition_terms = tuple(dict.fromkeys(match_stem(token) for token in named))
        required = [stem for stem in required if stem not in day_stems and stem not in condition_terms]
    agent_terms: tuple[str, ...] = ()
    doer = _WHO_VERB.search(normalized)
    if doer is not None and intent is QuestionIntent.GENERAL:
        verb = match_stem(doer.group(1))
        if verb in required and verb not in capitalised:
            agent_terms = (verb,)
    entity_terms = tuple(stem for stem in required if stem in capitalised or stem.isdigit())
    counted = _HOW_MANY_OF.search(normalized)
    counted_word = counted.group(1) if counted and match_stem(counted.group(1)) in required else None
    return QuestionProfile(
        intent=intent,
        answer_types=tuple(dict.fromkeys(answer_types)),
        required_terms=tuple(required),
        entity_terms=entity_terms,
        entity_names=tuple(capitalised.get(stem, stem) for stem in entity_terms),
        soft_terms=tuple(soft),
        cue_groups=tuple(cue_groups),
        dimensions=tuple(dimensions),
        time_sensitive=time_sensitive,
        live_required=live,
        instruction_like=INSTRUCTION_LIKE in text_risks(question),
        comparison=bool(_COMPARISON.search(question)),
        names_identified=names_identified,
        other_landmark_ids=tuple(sorted(detected - {landmark_id})),
        wants_definition=bool(_DEFINITION.search(normalized)),
        wants_agent=intent is QuestionIntent.BUILDER,
        agent_terms=agent_terms,
        wants_reason=bool(_WHY.search(normalized)),
        weekdays=weekdays,
        wants_schedule=wants_schedule,
        condition_terms=condition_terms,
        counted_word=counted_word,
    )


def listing_named_by_question(listing: str | None, statement: str, profile: QuestionProfile) -> bool:
    """Whether a guide listing is what the question asks about: the question's names all stand in the
    listing's heading or the statement, and at least one of them in the heading itself (``How much is the
    Sound and Light show?`` and the entry ``Pyramids Sound and Light Show``). Such a statement is about the
    entry it stands under, whatever else its passage mentions."""
    if not listing or not profile.entity_terms:
        return False
    heading = frozenset(content_stems(listing))
    stems = heading | frozenset(content_stems(statement))
    return any(term_covered(term, heading) for term in profile.entity_terms) and all(
        term_covered(term, stems) for term in profile.entity_terms
    )


VISITOR_INTENTS: Final = frozenset(
    {
        QuestionIntent.OPENING_HOURS,
        QuestionIntent.OPENING_STATUS,
        QuestionIntent.PRICE,
        QuestionIntent.ACCESS,
    }
)
"""Questions about practical visitor information, which changes over time."""
_SCHEDULE_STEMS: Final = _stems("weekend weekends weekday weekdays daily day days week")
_STATUS_STEMS: Final = _stems(
    "open opens opened opening closed close closes closing reopened public visitor visitors tourist "
    "tourists tourism accessible"
)


def landmark_stems(landmark_id: str, aliases: AliasTable | None) -> frozenset[str]:
    """Match stems of the words of the landmark's own names."""
    if aliases is None:
        return frozenset()
    return aliases.derived(
        "match_stems",
        landmark_id,
        lambda: frozenset(
            stem for alias in aliases.for_landmark(landmark_id) for stem in content_stems(alias)
        ),
    )


def _capitalised_stems(question: str) -> dict[str, str]:
    """Stem -> word as written, for words with a capital letter anywhere but the first word of the question.
    The written form keeps letters and digits only, so it is safe to repeat in a notice."""
    words = _UPPERCASE_WORD.findall(question)
    first = question.split(maxsplit=1)[0].strip("\"'([") if question.split() else ""
    stems: dict[str, str] = {}
    for position, word in enumerate(words):
        if position == 0 and word == first:
            continue
        for part in _WORD.findall(word):
            for stem in content_stems(part):
                stems.setdefault(stem, part)
    return stems


# --- what a sentence states ---------------------------------------------------------------------------------

_CURRENCY: Final = re.compile(
    r"(\b(LE|EGP|USD|EUR|GBP)\s?\d|[$€£]\s?\d|\b\d[\d,.]*\s?(Egyptian\s+)?(pounds?|dollars?|euros?|piastres?)\b)"
)
_TICKET_PRICE: Final = re.compile(r"\bLE\s?\d|\bEGP\s?\d")
_CLOCK: Final = re.compile(r"\b\d{1,2}(:\d{2})?\s?(AM|PM|am|pm|a\.m\.|p\.m\.)(?!\w)|\b\d{1,2}:\d{2}\b")
_MEASURE: Final = re.compile(
    r"(?P<num>\d[\d,]*(?:\.\d+)?)\s?(?P<unit>kilometres?|kilometers?|metres?|meters?|km|cm|mm|mi|miles?|m|ft|feet|"
    r"foot|tons?|tonnes?|kg)(?![\w])",
    re.IGNORECASE,
)
_NUMBER_WORDS: Final = frozenset(
    [
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "twenty",
        "thirty",
        "forty",
        "fifty",
        "sixty",
        "seventy",
        "eighty",
        "ninety",
        "hundred",
        "thousand",
        "million",
        "dozen",
    ]
)
_NUMBER_TOKEN: Final = re.compile(r"\d[\d,.]*|[A-Za-z]+")
_NUMBER_WINDOW: Final = 4
_ERA_YEAR: Final = re.compile(r"\b\d{1,4}\s?(BCE?|AD|CE|AH)\b|\b(AD|CE)\s?\d{1,4}\b")
_PLAIN_YEAR: Final = re.compile(
    r"(?<![\d.,])(1[0-9]{3}|20[0-9]{2})(s)?(?![\d,])(?!\s?(m|km|ft|feet|metres?|meters?|tons?)\b)"
)
_DATE_WORDS: Final = re.compile(
    r"\b(\d{1,2}(st|nd|rd|th)[- ]centur(y|ies)|centur(y|ies)|dynasty|reign\s+of|regnal|"
    r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,4}|"
    r"\d{1,2}\s+(january|february|march|april|may|june|july|august|september|october|november|december)|"
    r"january|february|april|june|july|august|september|october|november|december)\b",
    re.IGNORECASE,
)
_PLACE_NAME: Final = re.compile(
    r"\b(in|at|on|near|opposite|of|from)\s+(?:the\s+)?(?:[a-z-]+\s+){0,2}[A-Z][\w'’-]+"
)
_CAPITALISED: Final = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]+")
_AGENT: Final = re.compile(
    r"\bby\s+(?!reference\b|means\b|way\b|comparison\b|analogy\b|contrast\b|virtue\b)"
    r"(?:the\s+)?(?:[a-z-]+\s+){0,4}[A-Z][\w'’-]+"
    r"|\b(?:reign|rule|order|orders|direction|supervision)\s+of\s+(?:the\s+)?(?:[a-z-]+\s+){0,3}[A-Z][\w'’-]+"
    r"|\b[A-Z][\w'’-]+(?:\s+(?:[A-Z][\w'’-]+|I{1,3}|IV|V|VI{0,3}))*\s+(?:had\s+)?"
    r"(?:built|constructed|erected|commissioned|created|carved|founded|established|fortified|ordered)\b"
    r"|\bfor\s+the\s+(?:king|queen|pharaoh|sultan)\s+[A-Z][\w'’-]+"
)
_VISITOR_WORDS: Final = re.compile(
    r"\b(tickets?|admission|entrance\s+fee|opening\s+hours|buses|microbus(es)?|taxi|shuttle|convoy|flights?|"
    r"tram|booking|bookings|baksheesh|hotel|hotels|tour\b|tours\b|ticket\s+office|you\s+(can|must|need|should)|"
    r"you'll|open\s+to\s+(the\s+public|visitors|tourism))\b",
    re.IGNORECASE,
)


def has_date(text: str) -> bool:
    return bool(_ERA_YEAR.search(text) or _PLAIN_YEAR.search(text) or _DATE_WORDS.search(text))


def has_money(text: str) -> bool:
    return bool(_CURRENCY.search(text))


def has_clock_time(text: str) -> bool:
    return bool(_CLOCK.search(text))


def has_measure(text: str) -> bool:
    return bool(_MEASURE.search(text))


def has_number(text: str) -> bool:
    if re.search(r"\d", text):
        return True
    return any(token in _NUMBER_WORDS for token in _WORD.findall(text.lower()))


def has_place(text: str) -> bool:
    """A place name after a preposition (``in Giza``, ``on the western bank of Lake Nasser``)."""
    return bool(_PLACE_NAME.search(text))


def has_person(text: str) -> bool:
    return bool(_CAPITALISED.search(text))


_STATES_LOCATION: Final = re.compile(
    r"\b(located|situated|lies|lie)\b\s+(?:[\w-]+\s+){0,3}?(in|on|at|near|opposite|within|outside|between)\b",
    re.IGNORECASE,
)


def states_location(text: str) -> bool:
    """``located on the Mediterranean coast``, ``lies on the east side``: a statement of where something is,
    as opposed to a sentence that merely contains the word *location*."""
    return bool(_STATES_LOCATION.search(text))


def has_agent(text: str) -> bool:
    """Whether the sentence names who did something: ``by Sultan Qaitbay``, ``during the reign of Khafre``,
    ``Thutmose IV erected``. A capitalised word alone is not an agent."""
    return bool(_AGENT.search(text))


_BY_NAME: Final = re.compile(
    r"\bby\s+(?!reference\b|means\b|way\b|comparison\b|analogy\b|contrast\b|virtue\b|then\b|now\b)"
    r"(?:the\s+|an?\s+)?(?:[a-z-]+\s+){0,3}[A-ZÀ-ÖØ-Þ][\w'’-]+"
)
_PASSIVE_AUXILIARY: Final = frozenset({"was", "were", "been", "being", "is", "are", "be", "got"})
_MAX_SUBJECT_GAP: Final = 1
_SUBJECT_PRONOUNS: Final = frozenset({"he", "she", "they", "who"})
_POSSESSIVE_GAPS: Final = frozenset({"", "'", "\u2019"})
_MAX_BY_DISTANCE: Final = 70
"""Characters between a verb and the ``by <Name>`` phrase that names its doer."""


def names_doer(text: str, verb_stems: Sequence[str]) -> bool:
    """Whether the sentence says who did what one of ``verb_stems`` names (``Who rediscovered it?``): a
    ``by <Name>`` phrase shortly after that verb, or a name standing directly before it as its subject
    (``Burckhardt found the small temple``, ``the British fleet bombarded``, ``Naville's excavations``,
    ``When Mohammad Ali became ruler, he renovated ...``). A passive without a ``by`` phrase (``a small
    building was also found``) names no one; a ``by`` phrase that belongs to another verb (``known by its
    Greek name``) and a name the verb merely follows after a comma (``the Citadel of Qaitbey, built near
    ...``) do not name the doer of this one."""
    words = [(found.group(0), found.start(), found.end()) for found in _WORD.finditer(text)]
    for position, (word, _start, end) in enumerate(words):
        if not any(covers(stem, [match_stem(word.lower())]) for stem in verb_stems):
            continue
        by_name = _BY_NAME.search(text, end)
        if by_name is not None and by_name.start() - end <= _MAX_BY_DISTANCE:
            return True
        if _subject_is_named(text, words, position):
            return True
    return False


def _subject_is_named(text: str, words: Sequence[tuple[str, int, int]], position: int) -> bool:
    """A name within two words before the verb with nothing but spaces (or a possessive) between them, or
    a subject pronoun there that stands for a name earlier in the sentence."""
    index = position
    for _step in range(_MAX_SUBJECT_GAP + 1):
        if index == 0:
            return False
        previous, previous_start, previous_end = words[index - 1]
        if text[previous_end : words[index][1]].strip() not in _POSSESSIVE_GAPS:
            return False  # punctuation: the verb starts another phrase
        lowered = previous.lower()
        if lowered in _PASSIVE_AUXILIARY:
            return False
        if lowered in _SUBJECT_PRONOUNS:
            return bool(_CAPITALISED.search(text[:previous_start]))
        if previous[:1].isupper() and (previous_start > 0 or lowered not in STOPWORDS):
            return True
        index -= 1
    return False


_PATRON: Final = re.compile(
    r"\b(?:reign|rule|order|orders|direction|supervision)\s+of\s+(?:the\s+)?(?:[a-z-]+\s+){0,3}[A-Z][\w'’-]+"
    r"|\bfor\s+the\s+(?:king|queen|pharaoh|sultan)\s+[A-Z][\w'’-]+"
)


_BUILD_VERBS: Final = BUILD_CUES - _stems("inception")
"""The build cues that are verbs: ``Wikidata records the inception`` has no builder for a subject."""


def names_builder(text: str) -> bool:
    """Whether the sentence says who built the thing: the doer of a verb of building (``created by
    Egyptians of the Old Kingdom``, ``Thutmose IV erected``), or the ruler it was made under or for
    (``in the reign of Khafre``, ``for the king Khufu``). A name after ``by`` elsewhere in the sentence is
    not a builder."""
    return names_doer(text, sorted(_BUILD_VERBS)) or bool(_PATRON.search(text))


_REASON: Final = re.compile(
    r"\b(because|due\s+to|owing\s+to|in\s+order\s+to|so\s+that|so\s+as\s+to|to\s+(avoid|prevent|protect|save|"
    r"commemorate|honou?r|celebrate|defend|guard)|as\s+a\s+result|consequently|therefore|thus|hence|"
    r"reason|reasons|purpose|intended\s+to|meant\s+to|designed\s+to|served\s+to|caused\s+by|"
    r"concerns?\s+about|threatened|contrary\s+to|myth|legend|hypothes[ie]s|unclear|unknown|mystery)\b",
    re.IGNORECASE,
)


def states_reason(text: str) -> bool:
    """Whether a sentence gives a reason or purpose, or addresses the premise of a *why* question (it calls
    it a myth, or says the reason is unknown)."""
    return bool(_REASON.search(text))


_DAY_ALTERNATIVES: Final = (
    ("monday", "mon", "mo"),
    ("tuesday", "tues", "tue", "tu"),
    ("wednesday", "wed", "we"),
    ("thursday", "thurs", "thur", "thu", "th"),
    ("friday", "fri", "fr"),
    ("saturday", "sat", "sa"),
    ("sunday", "sun", "su"),
)
_DAY_INDEX: Final = {name: index for index, names in enumerate(_DAY_ALTERNATIVES) for name in names}
_DAY_TOKEN: Final = "|".join(sorted(_DAY_INDEX, key=len, reverse=True))
_FULL_DAY: Final = re.compile(rf"\b({'|'.join(_WEEKDAY_NAMES)})s?\b", re.IGNORECASE)
_DAY_RANGE: Final = re.compile(
    rf"\b(?P<first>{_DAY_TOKEN})\.?\s?(?:[-–—]|to|through|until|till)\s?(?P<last>{_DAY_TOKEN})\b\.?",
    re.IGNORECASE,
)
_ABBREVIATED_DAY_WITH_TIME: Final = re.compile(
    r"\b(?P<day>Mon|Tues?|Wed|Thur?s?|Fri|Sat|Sun)\.?:?\s+(?=\d{1,2}(:\d{2})?\s?(AM|PM|am|pm)|\d{1,2}:\d{2})"
)
_EVERY_DAY: Final = re.compile(
    r"\b(daily|every\s+day|each\s+day|seven\s+days\s+a\s+week|7\s+days\s+a\s+week|all\s+week)\b",
    re.IGNORECASE,
)
_DAYS_IN_WEEK: Final = 7


def weekly_schedule(text: str) -> frozenset[int] | None:
    """The days of the week a statement names (0 = Monday), or ``None`` when it names none. ``Daily`` and
    ``every day`` name all seven; ``Sa-Th`` is a range that wraps around the week. Abbreviations count only
    in a range or directly before a clock time, so ``the sun`` and ``we`` are not days."""
    days: set[int] = set()
    if _EVERY_DAY.search(text):
        days.update(range(_DAYS_IN_WEEK))
    for found in _DAY_RANGE.finditer(text):
        first = _DAY_INDEX[found.group("first").lower()]
        last = _DAY_INDEX[found.group("last").lower()]
        span = (last - first) % _DAYS_IN_WEEK
        days.update((first + offset) % _DAYS_IN_WEEK for offset in range(span + 1))
    for found in _FULL_DAY.finditer(text):
        days.add(_DAY_INDEX[found.group(1).lower()])
    for found in _ABBREVIATED_DAY_WITH_TIME.finditer(text):
        days.add(_DAY_INDEX[found.group("day").lower()])
    return frozenset(days) if days else None


def supports_condition(text: str, profile: QuestionProfile) -> bool:
    """Whether a statement states the time condition of a visitor question itself: a schedule by day of the
    week for a question about a day, and the month, season, holiday or time of day the question names. A
    statement that something is "open to the public" supports no such condition."""
    if (profile.weekdays or profile.wants_schedule) and weekly_schedule(text) is None:
        return False
    if not profile.condition_terms:
        return True
    stems = frozenset(content_stems(text))
    return all(covers(term, stems) for term in profile.condition_terms)


_CLOCK_VALUE: Final = re.compile(
    r"\b(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s?(?P<half>AM|PM|am|pm|a\.m\.|p\.m\.)(?!\w)|"
    r"\b(?P<hour24>[01]?\d|2[0-3]):(?P<minute24>[0-5]\d)\b"
)
_HALF_DAY_HOURS: Final = 12
_MINUTES: Final = 60


def clock_times(text: str) -> tuple[float, ...]:
    """Clock times stated in ``text`` as minutes after midnight, in order (``9AM-8PM`` -> 540, 1200)."""
    values: list[float] = []
    for found in _CLOCK_VALUE.finditer(text):
        if found.group("half"):
            hour = int(found.group("hour")) % _HALF_DAY_HOURS
            if found.group("half").lower().startswith("p"):
                hour += _HALF_DAY_HOURS
            minute = int(found.group("minute") or 0)
        else:
            hour, minute = int(found.group("hour24")), int(found.group("minute24"))
        values.append(float(hour * _MINUTES + minute))
    return tuple(values)


_AMOUNT: Final = re.compile(
    r"(?:\b(?:LE|EGP|USD|EUR|GBP)\s?|[$€£]\s?)(?P<lead>\d[\d,]*(?:\.\d+)?)|"
    r"\b(?P<trail>\d[\d,]*(?:\.\d+)?)\s?(?:Egyptian\s+)?(?:pounds?|dollars?|euros?)\b"
)


def money_amounts(text: str) -> tuple[float, ...]:
    """Amounts of money stated in ``text`` (``LE150`` -> 150), without currency conversion."""
    values: list[float] = []
    for found in _AMOUNT.finditer(text):
        raw = found.group("lead") or found.group("trail")
        values.append(float(raw.replace(",", "")))
    return tuple(values)


_YEAR_NUMBER: Final = re.compile(
    r"(?<![\d,.])(?:(?P<prefix>AD|CE)\s?)?(?P<num>\d{1,4})(?!\d|,\d|\.\d)(?:\s?(?P<era>BCE|BC|AD|CE|AH))?"
)
_CENTURY: Final = re.compile(
    r"\b(?P<ordinal>\d{1,2})(?:st|nd|rd|th)[-\s]centur(?:y|ies)(?:\s?(?P<era>BCE|BC|AD|CE))?", re.IGNORECASE
)
_RANGE_GAP: Final = re.compile(r"^\s*(?:[-–—]|to|and|or|until|till)\s*(?:c\.\s*)?$")
_MIN_PLAIN_YEAR: Final = 1000
_MAX_PLAIN_YEAR: Final = 2099
_CENTURY_YEARS: Final = 100


def stated_years(text: str) -> tuple[float, ...]:
    """Calendar years a sentence states, BC years negative (``c. 2590-2566 BC`` -> -2590, -2566; ``26th
    century BCE`` -> -2600, -2501). A number counts as a year when it carries an era, shares one with the
    number after it (``1274 BC and 1244 BC``, ``2600 and 2500 BC``) or is a plain four-digit year. Hijri
    years are left out: they are not comparable with the others."""
    years: list[float] = []
    for century in _CENTURY.finditer(text):
        ordinal = int(century.group("ordinal"))
        if (century.group("era") or "").upper().startswith("BC"):
            years.extend((float(-ordinal * _CENTURY_YEARS), float(-(ordinal - 1) * _CENTURY_YEARS - 1)))
        else:
            years.extend((float((ordinal - 1) * _CENTURY_YEARS + 1), float(ordinal * _CENTURY_YEARS)))
    spans = [span for found in _CENTURY.finditer(text) for span in [found.span()]]
    matches = [
        found
        for found in _YEAR_NUMBER.finditer(text)
        if not any(start <= found.start() < end for start, end in spans)
    ]
    inherited: str | None = None
    following_start: int | None = None
    for found in reversed(matches):
        era = (found.group("era") or found.group("prefix") or "").upper()
        if not era and inherited and following_start is not None:
            gap = text[found.end() : following_start]
            era = inherited if _RANGE_GAP.match(gap) else ""
        number = int(found.group("num"))
        inherited, following_start = (era or None), found.start()
        if era == "AH":
            continue
        if era.startswith("BC"):
            years.append(float(-number))
        elif era or _MIN_PLAIN_YEAR <= number <= _MAX_PLAIN_YEAR:
            years.append(float(number))
    return tuple(sorted(set(years)))


_COUNT_TOKEN: Final = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?|[A-Za-z][A-Za-z-]*")
_MAX_MODIFIERS: Final = 2
_NOT_A_MODIFIER: Final = frozenset(
    [
        "the",
        "a",
        "an",
        "of",
        "in",
        "on",
        "at",
        "by",
        "for",
        "to",
        "from",
        "with",
        "and",
        "or",
        "but",
        "than",
        "as",
        "that",
        "which",
        "who",
        "first",
        "second",
        "third",
        "last",
        "other",
        "another",
        "more",
        "less",
        "most",
        "about",
        "around",
        "over",
        "under",
        "after",
        "before",
    ]
)


_WORD_VALUES: Final = {
    "two": 2.0,
    "three": 3.0,
    "four": 4.0,
    "five": 5.0,
    "six": 6.0,
    "seven": 7.0,
    "eight": 8.0,
    "nine": 9.0,
    "ten": 10.0,
    "eleven": 11.0,
    "twelve": 12.0,
    "dozen": 12.0,
}


def counted_values(text: str, terms: Sequence[str]) -> tuple[float, ...] | None:
    """The numbers that count one of ``terms`` in the sentence (``three massive terraces`` -> 3, ``1,036
    blocks`` -> 1036), or ``None`` when no number counts any of them. The number has to stand directly
    before the noun, with at most two describing words and no punctuation or function word between them:
    ``500 workers, the first block`` counts workers, not blocks. A number word without a fixed value
    (``hundreds of blocks``) counts but contributes no value."""
    tokens = list(_COUNT_TOKEN.finditer(text))
    values: list[float] = []
    counted = False
    for position, token in enumerate(tokens):
        word = token.group(0)
        if not (word[:1].isdigit() or word.lower() in _NUMBER_WORDS):
            continue
        previous = token
        for following in tokens[position + 1 : position + 2 + _MAX_MODIFIERS]:
            if text[previous.end() : following.start()].strip():
                break  # punctuation ends the phrase the number belongs to
            candidate = following.group(0)
            if any(covers(term, [match_stem(candidate.lower())]) for term in terms):
                counted = True
                if word[:1].isdigit():
                    values.append(float(word.replace(",", "")))
                elif word.lower() in _WORD_VALUES:
                    values.append(_WORD_VALUES[word.lower()])
                break
            if candidate.lower() in _NOT_A_MODIFIER or not candidate.islower():
                break
            previous = following
    return tuple(values) if counted else None


def number_near(text: str, terms: Sequence[str]) -> bool:
    """Whether a number counts one of ``terms`` in the sentence, which is what a *how many* question needs
    (see ``counted_values``); a number elsewhere in the sentence does not count."""
    return counted_values(text, terms) is not None


_OPENING: Final = re.compile(
    r"\b(open|opens|opened|reopened|reopens|closed|closes|closure|daily|every\s+day)\b", re.IGNORECASE
)


def states_opening(text: str) -> bool:
    """Whether a statement says that, or when, something is open: it uses a word of opening or closing,
    names days of the week, or gives a time of day. A price or a route does not."""
    return bool(_OPENING.search(text)) or weekly_schedule(text) is not None or has_clock_time(text)


_DETECTORS: Final = {
    AnswerType.DATE: has_date,
    AnswerType.PERSON: has_person,
    AnswerType.MEASURE: has_measure,
    AnswerType.NUMBER: has_number,
    AnswerType.MONEY: has_money,
    AnswerType.CLOCK_TIME: has_clock_time,
    AnswerType.PLACE: has_place,
}


def satisfied_types(text: str, wanted: Sequence[AnswerType]) -> tuple[AnswerType, ...]:
    """The wanted answer types that ``text`` contains an expression of."""
    return tuple(kind for kind in wanted if _DETECTORS[kind](text))


def is_visitor_statement(text: str) -> bool:
    """A statement of practical visitor information: a ticket price, a clock time, or visitor logistics
    wording. Such statements change over time and are never quoted undated."""
    return bool(_CLOCK.search(text) or _VISITOR_WORDS.search(text) or _TICKET_PRICE.search(text))


_UNIT_METRES: Final = {
    "m": 1.0,
    "metre": 1.0,
    "metres": 1.0,
    "meter": 1.0,
    "meters": 1.0,
    "ft": 0.3048,
    "feet": 0.3048,
    "foot": 0.3048,
    "km": 1000.0,
    "kilometre": 1000.0,
    "kilometres": 1000.0,
    "kilometer": 1000.0,
    "kilometers": 1000.0,
    "cm": 0.01,
    "mm": 0.001,
    "mi": 1609.344,
    "mile": 1609.344,
    "miles": 1609.344,
}
_WEIGHT_UNITS: Final = frozenset({"ton", "tons", "tonne", "tonnes", "kg"})
_DIMENSION_CUES: Final = {
    "height": ("high", "tall", "height", "higher", "rises"),
    "length": ("long", "length"),
    "width": ("wide", "width"),
    "distance": ("km", "kilometres", "kilometers", "miles", "mi", "inland", "away"),
}
_CUE_WINDOW: Final = 60


def dimension_values(text: str, dimension: str) -> tuple[float, ...]:
    """Lengths in metres stated in ``text`` next to a cue word of ``dimension`` (within 60 characters; the
    nearest cue decides, so ``73 m long, 20 m high`` yields one length and one height). ``size`` accepts any
    length; weights are returned in their own unit."""
    lowered = text.lower()
    values: list[float] = []
    for match in _MEASURE.finditer(text):
        unit = match.group("unit").lower()
        number = float(match.group("num").replace(",", ""))
        is_weight = unit in _WEIGHT_UNITS
        if dimension == "weight":
            if is_weight:
                values.append(number)
            continue
        if is_weight:
            continue
        metres = number * _UNIT_METRES.get(unit, 1.0)
        if dimension == "size" or _nearest_dimension(lowered, match.start(), match.end()) == dimension:
            values.append(round(metres, 3))
    return tuple(values)


def _nearest_dimension(lowered: str, start: int, end: int) -> str | None:
    best: tuple[int, str] | None = None
    for name, cues in _DIMENSION_CUES.items():
        for cue in cues:
            for found in re.finditer(r"(?<!\w)" + re.escape(cue) + r"(?!\w)", lowered):
                distance = min(abs(found.start() - end), abs(start - found.end()))
                if distance <= _CUE_WINDOW and (best is None or distance < best[0]):
                    best = (distance, name)
    return best[1] if best else None
