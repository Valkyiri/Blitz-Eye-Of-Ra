"""Evidence-constrained answer generation (FR-6, FR-7, D-007; Milestone 8 brief §3 and §4).

The generator is deterministic and extractive. It never writes a fact: every factual sentence about the
landmark is a verbatim sentence of a retrieved passage, framed as what that source states and cited to it.
What the rules decide is *whether* a sentence may be quoted for a question:

1. The recognition decision is taken as given. An ``Unknown`` yields no sentence at all. A low calibrated
   confidence changes the wording to "may show" and adds a notice that everything quoted describes the
   landmark, not the photograph.
2. A question is profiled (``question_analysis``). A sentence answers it only if it contains the question's
   own terms (all of one or two, 60 % of more; names and numbers are mandatory), one member of each synonym
   group the question implies (built / carved / constructed), and an expression of the kind asked for (a
   date for *when*, a measure for *how tall*, an amount of money for a price, a clock time for hours).
3. The sentence has to be about the landmark: a passage from a document on another subject counts only when
   the sentence, its guide listing or its section names the landmark, or when the question itself names the
   entity the sentence is about. With no question terms left ("When was it built?") the landmark has to be
   the subject of the sentence, and sections on fringe theories are not used.
4. Visitor information (hours, prices, access) is quoted only with the date the source gives for it, never
   as current fact, and not at all when that date is older than the configured limit.
5. If nothing passes, the question is not answered and a notice says so. A premise the sources do not
   confirm, two sources that give different values, a question about another landmark, a comparison and an
   instruction-like question each produce their own notice.

The claim "source S states X" is supported by S containing X verbatim, which ``grounding.verify_claims``
re-checks independently. Whether X is true, and whether it fully answers the question, is not established
here; that needs the human audit of AC-10 to AC-12.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answers import (
    AnswerClaim,
    AnswerNotice,
    AnswerStatus,
    Citation,
    ClaimKind,
    GroundedAnswer,
    unknown_answer,
)
from eye_of_ra.domain.corpus import CorpusChunk, SourceScope
from eye_of_ra.domain.corroboration import (
    RELATIVE_TOLERANCE,
    answer_values,
    independent,
    near_duplicate,
    statements_agree,
    values_disagree,
)
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.evidence import EvidencePack, ImageEvidence, TextEvidence
from eye_of_ra.domain.fusion import LOW_CONFIDENCE, ensure_related_annotation, quotable
from eye_of_ra.domain.question_analysis import (
    AnswerType,
    QuestionIntent,
    QuestionProfile,
    analyse_question,
    content_stems,
    covers,
    has_measure,
    is_visitor_statement,
    landmark_stems,
    listing_named_by_question,
    match_stem,
    names_builder,
    names_doer,
    number_near,
    required_count,
    satisfied_types,
    states_location,
    states_opening,
    states_reason,
    supports_condition,
    synonyms,
    term_covered,
)
from eye_of_ra.domain.recognition import Identified, Unknown
from eye_of_ra.domain.safety import is_safe_to_quote, plain_text
from eye_of_ra.domain.source_statements import (
    SourceClass,
    SourceInfo,
    SourceSentence,
    contains_quote,
    source_sentences,
)
from eye_of_ra.domain.statement_scope import (
    LandmarkNames,
    QuestionScope,
    StatementScope,
    landmark_names,
    question_scope,
    quote_scope,
    scope_conflict,
)
from eye_of_ra.domain.taxonomy import Landmark, LandmarkRegistry

# Notice codes (also the reason codes an evaluation compares against).
LOW_CONFIDENCE_NOTICE: Final = "low_confidence_identification"
QUESTION_UNANSWERED: Final = "question_unanswered"
PREMISE_UNCONFIRMED: Final = "premise_unconfirmed"
TIME_SENSITIVE: Final = "time_sensitive_information"
STALE_EVIDENCE: Final = "stale_evidence"
LIVE_UNAVAILABLE: Final = "live_information_unavailable"
CONFLICTING_SOURCES: Final = "conflicting_sources"
OTHER_LANDMARK: Final = "question_about_other_landmark"
COMPARISON: Final = "comparison_not_computed"
INSTRUCTION_QUESTION: Final = "instruction_like_question"
SUSPICIOUS_PASSAGE: Final = "suspicious_passage_text"
VERIFICATION_WITHHELD: Final = "statements_withheld_by_verification"
WIDER_SCOPE: Final = "statement_about_wider_scope"
"""A quoted statement is about the site or several monuments together, not the identified one alone."""
FIGURE_WITHHELD: Final = "figure_for_wider_scope_withheld"
"""The sources give a count or measure only for the site as a whole; it is not quoted for the monument."""
UNCATALOGUED_SOURCE: Final = "uncatalogued_source_not_quoted"
"""A retrieved passage came from a document that is not in the pinned source catalogue."""

CAVEAT_CODES: Final = frozenset(
    {
        LOW_CONFIDENCE_NOTICE,
        PREMISE_UNCONFIRMED,
        TIME_SENSITIVE,
        STALE_EVIDENCE,
        LIVE_UNAVAILABLE,
        CONFLICTING_SOURCES,
        COMPARISON,
        SUSPICIOUS_PASSAGE,
        VERIFICATION_WITHHELD,
        WIDER_SCOPE,
        UNCATALOGUED_SOURCE,
    }
)
"""Notices that turn an answered question into a qualified one."""

VALUE_TOLERANCE: Final = RELATIVE_TOLERANCE
"""Relative difference above which two stated measures of one dimension count as disagreeing (the corpus
conflict detector's tolerance, ``claims.MEASURE_TOLERANCE``)."""
_MAX_CORROBORATION: Final = 3
_OBJECT_POSITION: Final = re.compile(
    r"\b(?:of|in|at|near|from|inside|behind|between|around|under|beneath|beside|to|on|by|with|for|"
    r"towards?|facing|opposite|into|onto|over|above|below|across|and)\s+(?:the\s+)?$",
    re.IGNORECASE,
)
"""Words after which a name is the object of a phrase (``the core body of the Sphinx``), not the subject."""
_MAX_QUOTE_CHARS: Final = 400
_MAX_JOINED_CHARS: Final = 480
_MAX_SUBJECT_OFFSET: Final = 40
_MAX_COPULA_DISTANCE: Final = 160
_MAX_ENTITY_CHARS: Final = 40
_FRINGE_SECTION: Final = re.compile(
    r"pseudo|fringe|myth|legend|hypothes|speculat|popular culture|fiction|conspirac|controvers|dissenting|"
    r"alternative theor",
    re.IGNORECASE,
)
_GENERIC_SUBJECT: Final = re.compile(
    r"^the\s+(?!(?:small|smaller|other|second|adjacent|older|earlier|nearby|neighbouring|neighboring|former|"
    r"new|next|lower|upper|middle|inner|outer)\s)(\w+\s+)?(monument|temple|temples|statue|citadel|fort|"
    r"fortress|structure|complex|site|building|pyramid|mosque|church|tower|palace|museum|sphinx)\b",
    re.IGNORECASE,
)
"""A sentence that opens with "The temple" (not "The smaller temple") in the landmark's own document."""
_COPULA: Final = re.compile(
    r"\b(is|are|was|were)\s+(a|an|the|one|part|considered|labelled|located|situated)\b", re.IGNORECASE
)
_VISITOR_CUE: Final = re.compile(
    r"\b(open|opens|opening|hours|admission|ticket|tickets|entrance|entry|fee|fees)\b", re.IGNORECASE
)
_WORD: Final = re.compile(r"\w+", re.UNICODE)
_LISTING_INTENTS: Final = frozenset(
    {QuestionIntent.OPENING_HOURS, QuestionIntent.OPENING_STATUS, QuestionIntent.PRICE}
)
"""Questions answered from the landmark's own guide listing, or by a sentence about it that says so."""


@dataclass(frozen=True, slots=True)
class AnswerConfig:
    max_overview_passages: int = 3
    max_claims: int = 2
    low_confidence: float = LOW_CONFIDENCE
    visitor_info_max_age_days: int = 1095
    """Visitor information whose source date is older than this is not quoted (three years by default)."""

    def __post_init__(self) -> None:
        if self.max_claims < 1 or self.max_overview_passages < 1 or self.visitor_info_max_age_days < 1:
            raise DomainError("answer configuration values must be positive")


@dataclass(frozen=True, slots=True)
class _Candidate:
    passage: TextEvidence
    rank: int
    sentence: SourceSentence
    covered: int
    types: int
    subject: bool
    defining: bool
    fringe: bool
    missing_entities: tuple[str, ...]
    values: Mapping[str, tuple[float, ...]]
    strict: bool
    scope: StatementScope = StatementScope.MONUMENT
    scope_fits: bool = True
    """The statement is about what the question is about (the monument for a question about it)."""
    reasoned: bool = True
    """For a *why* question: the sentence gives a reason (always true for other questions)."""

    @property
    def order(self) -> tuple[int, int, int, int, int, int, int, int, int, int, int]:
        """Strict matches first, statements about the monument before statements about its site when the
        question is about the monument, single sentences before joined pairs, defining sentences before
        mentions, a stated reason before none for a *why* question, then coverage of the question's terms,
        mainstream before fringe sections, kinds of answer found, the landmark as subject, and finally the
        retriever's order."""
        return (
            0 if self.strict else 1,
            0 if self.scope_fits else 1,
            1 if self.sentence.joined else 0,
            0 if self.defining else 1,
            0 if self.reasoned else 1,
            -self.covered,
            1 if self.fringe else 0,
            -self.types,
            0 if self.subject else 1,
            self.rank,
            self.sentence.index,
        )


class _Draft:
    """Mutable builder for one answer: sentences, citations, claims and notices stay aligned."""

    def __init__(self, landmark: Landmark) -> None:
        self.landmark = landmark
        self.sentences: list[str] = []
        self.citations: list[Citation] = []
        self.claims: list[AnswerClaim] = []
        self.notices: list[AnswerNotice] = []
        self._text_labels: dict[str, str] = {}

    def add(self, claim: AnswerClaim, evidence_ids: Sequence[str]) -> None:
        index = len(self.sentences)
        self.sentences.append(claim.text)
        self.claims.append(claim)
        for label, evidence_id in zip(claim.labels, evidence_ids, strict=True):
            self.citations.append(Citation(label, evidence_id, index))

    def text_label(self, chunk_id: str) -> str:
        if chunk_id not in self._text_labels:
            self._text_labels[chunk_id] = f"T{len(self._text_labels) + 1}"
        return self._text_labels[chunk_id]

    def notice(self, code: str, text: str, *, lead: bool = False) -> None:
        if all(existing.code != code for existing in self.notices):
            self.notices.append(AnswerNotice(code, text, lead))

    def has_source_claims(self) -> bool:
        return any(claim.kind is ClaimKind.SOURCE_STATEMENT for claim in self.claims)

    def build(self, status: AnswerStatus, intent: QuestionIntent) -> GroundedAnswer:
        return GroundedAnswer(
            tuple(self.sentences),
            tuple(self.citations),
            abstained=False,
            status=status,
            claims=tuple(self.claims),
            notices=tuple(self.notices),
            question_intent=intent.value,
        )


@dataclass(frozen=True, slots=True)
class _Context:
    """What stays the same while one question about one landmark is answered."""

    landmark: Landmark
    profile: QuestionProfile
    aliases: AliasTable | None
    names: LandmarkNames
    question_scope: QuestionScope
    sources: Mapping[str, SourceInfo]
    today: date | None
    settings: AnswerConfig

    @property
    def landmark_id(self) -> str:
        return self.landmark.id


@dataclass(slots=True)
class _Skipped:
    """Why retrieved text was not quoted, for the notices."""

    suspicious: bool = False
    uncatalogued: bool = False
    wider_scope_figure: bool = False


@dataclass(frozen=True, slots=True)
class _Reference:
    """How a sentence relates to the landmark: it concerns it (``about``), and the landmark is what the
    sentence makes its statement about (``subject``) rather than something it mentions on the way."""

    about: bool = False
    subject: bool = False
    named: bool = False
    """The sentence itself names the landmark (by an alias or by its short form inside its site)."""


@dataclass(frozen=True, slots=True)
class _Support:
    """Evidence ids of retrieved passages that agree with, or contradict, one quoted statement."""

    corroborated_by: tuple[str, ...] = ()
    contradicted_by: tuple[str, ...] = ()


def generate_answer(
    pack: EvidencePack,
    registry: LandmarkRegistry,
    question: str | None = None,
    *,
    aliases: AliasTable | None = None,
    sources: Mapping[str, SourceInfo] | None = None,
    today: date | None = None,
    config: AnswerConfig | None = None,
) -> GroundedAnswer:
    """The grounded answer for one evidence pack. ``today`` dates the staleness rule (no rule without it);
    ``sources`` is the pinned source catalogue: it supplies publisher, title and retrieval date, and when it
    is given a passage from a document outside it is not quoted."""
    settings = config or AnswerConfig()
    if isinstance(pack.decision, Unknown):
        return unknown_answer(pack, registry)
    decision: Identified = pack.decision
    landmark = registry.landmark(decision.top.landmark_id)
    if landmark is None:
        raise DomainError(f"identified landmark {decision.top.landmark_id} is not in the registry")
    supporting = [item for item in pack.visual if item.landmark_id == landmark.id]
    if not supporting:
        return GroundedAnswer(
            (), (), abstained=True, abstain_reason="No reference image supports the identification."
        )
    draft = _Draft(landmark)
    _identification(draft, decision, supporting, registry, settings)
    names = landmark_names(registry, landmark, aliases)
    profile = analyse_question(question, landmark.id, aliases)
    context = _Context(
        landmark, profile, aliases, names, question_scope(question, names), sources or {}, today, settings
    )
    passages = ensure_related_annotation(pack.text, landmark.id, aliases)

    if profile.intent is QuestionIntent.OVERVIEW:
        _overview(draft, passages, context)
        return draft.build(_status(draft, asked=False), profile.intent)
    if profile.instruction_like:
        draft.notice(
            INSTRUCTION_QUESTION,
            "The question reads as an instruction rather than a question about the landmark; questions are "
            "used only as search queries, so it is not answered.",
        )
        return draft.build(AnswerStatus.UNANSWERED, profile.intent)
    if profile.other_landmark_ids and not names.individual.detect(question or ""):
        # The question names another landmark and not this one by a name of its own. A name this landmark
        # shares with its site ("Small Temple of Abu Simbel" contains "Abu Simbel") does not make the
        # question one about it.
        others = [item.name_en for item in map(registry.landmark, profile.other_landmark_ids) if item]
        draft.notice(
            OTHER_LANDMARK,
            f"The question names {_join(others)}, which is not the landmark identified in the photograph "
            f"({landmark.name_en}); it is not answered from this landmark's sources.",
        )
        return draft.build(AnswerStatus.UNANSWERED, profile.intent)

    candidates, skipped = _candidates(passages, context)
    _skip_notices(draft, skipped)
    chosen = _with_contradiction(
        _select(candidates, profile, settings.max_claims), passages, context, settings.max_claims
    )
    stale: list[str] = []
    for candidate in chosen:
        _emit(draft, candidate, context, _support(candidate, chosen, candidates, context), stale)
    _question_notices(draft, context, chosen, stale, skipped)
    return draft.build(_status(draft, asked=True), profile.intent)


def _skip_notices(draft: _Draft, skipped: _Skipped) -> None:
    if skipped.suspicious:
        draft.notice(
            SUSPICIOUS_PASSAGE,
            "A retrieved passage contained instruction-like or markup text and was not quoted.",
        )
    if skipped.uncatalogued:
        draft.notice(
            UNCATALOGUED_SOURCE,
            "A retrieved passage came from a document that is not in the pinned source catalogue and was "
            "not quoted.",
        )


def _uncatalogued(passage: TextEvidence, sources: Mapping[str, SourceInfo]) -> bool:
    """With a source catalogue, only its documents may be quoted: a passage whose document is unknown has
    no publisher, no pinned revision and no retrieval date to answer for it."""
    return bool(sources) and passage.doc_id not in sources


# --- identification -----------------------------------------------------------------------------------------


def _identification(
    draft: _Draft,
    decision: Identified,
    supporting: Sequence[ImageEvidence],
    registry: LandmarkRegistry,
    settings: AnswerConfig,
) -> None:
    landmark = draft.landmark
    labels = tuple(f"V{index}" for index in range(1, len(supporting) + 1))
    ids = [item.image_id for item in supporting]
    site = registry.site(landmark.site_id)
    region = registry.region(landmark.region_id)
    where = f" at {site.name_en}" if site else ""
    where += f", {region.name_en}" if region else ""
    marks = "".join(f"[{label}]" for label in labels)
    low = decision.confidence < settings.low_confidence
    if low:
        first = (
            f"This photograph may show the {landmark.name_en} ({landmark.name_ar}){where}, but the visual "
            f"match is weak {marks}."
        )
    else:
        first = f"This photograph shows the {landmark.name_en} ({landmark.name_ar}){where} {marks}."
    draft.add(AnswerClaim(ClaimKind.IDENTIFICATION, first, landmark.id, labels), ids)
    groups = {item.source_group_id for item in supporting if item.source_group_id}
    photographers = (
        f"{len(groups)} photographer{'s' if len(groups) != 1 else ''}"
        if groups
        else "unrecorded photographers"
    )
    second = (
        f"The calibrated recognition confidence is {decision.confidence:.2f} (a rescaled score, not a "
        f"probability); {len(supporting)} reference photograph{'s' if len(supporting) != 1 else ''} by "
        f"{photographers} support the match {marks}."
    )
    draft.add(AnswerClaim(ClaimKind.CONFIDENCE, second, landmark.id, labels), ids)
    if low:
        draft.notice(
            LOW_CONFIDENCE_NOTICE,
            f"Because the match is weak, the photograph may show a different place; the statements quoted "
            f"here describe the {landmark.name_en} and apply to the photograph only if that identification "
            "is right.",
            lead=True,
        )


# --- overview -----------------------------------------------------------------------------------------------


def _overview(draft: _Draft, passages: Sequence[TextEvidence], context: _Context) -> None:
    emitted = 0
    skipped = _Skipped()
    for passage in passages:
        if emitted >= context.settings.max_overview_passages:
            break
        if passage.landmark_id != draft.landmark.id or not quotable(passage):
            continue
        if not is_safe_to_quote(passage.text):
            skipped.suspicious = True
            continue
        if _uncatalogued(passage, context.sources):
            skipped.uncatalogued = True
            continue
        sentences = [item for item in source_sentences(passage.text) if not item.is_listing_head]
        quote, last = _lead_quote(passage, sentences)
        if not quote or last is None:
            continue
        if _emit_statement(draft, passage, last, quote, context, _Support(), visitor=False) is None:
            emitted += 1
    _skip_notices(draft, skipped)
    _scope_notice(draft, context)
    if any(claim.time_sensitive for claim in draft.claims):
        _time_sensitive_notice(draft)


def _lead_quote(
    passage: TextEvidence, sentences: Sequence[SourceSentence]
) -> tuple[str, SourceSentence | None]:
    """The opening sentences of a passage up to the quote limit, verbatim and contiguous."""
    quote = ""
    last: SourceSentence | None = None
    for sentence in sentences:
        candidate = f"{quote} {sentence.text}".strip()
        if quote and (len(candidate) > _MAX_QUOTE_CHARS or not contains_quote(passage.text, candidate)):
            break
        quote, last = candidate, sentence
        if len(quote) >= _MAX_QUOTE_CHARS // 2:
            break
    if not contains_quote(passage.text, quote):
        return "", None
    return quote, last


# --- candidates ---------------------------------------------------------------------------------------------


def _candidates(passages: Sequence[TextEvidence], context: _Context) -> tuple[list[_Candidate], _Skipped]:
    """Every statement of the pack that may be quoted for the question (strict matches and premise-relaxed
    ones), and what was left out and why. A sentence that opens with a reference to the one before it is
    also tried joined to that sentence when it does not match on its own."""
    found: list[_Candidate] = []
    skipped = _Skipped()
    profile, landmark_id, aliases = context.profile, context.landmark_id, context.aliases
    for rank, passage in enumerate(passages):
        if passage.landmark_id != landmark_id:
            continue
        if not is_safe_to_quote(passage.text):
            skipped.suspicious = True
            continue
        if _uncatalogued(passage, context.sources):
            skipped.uncatalogued = True
            continue
        # A passage about a related landmark is not quoted as a whole; a sentence of it that itself names
        # the identified landmark may be.
        related = not quotable(passage, profile.other_landmark_ids)
        section_names = _names(passage.section, landmark_id, aliases)
        scope = _PassageScope(
            own=passage.scope in {SourceScope.LANDMARK.value, SourceScope.SITE.value},
            section_names=section_names,
            fringe=bool(_FRINGE_SECTION.search(passage.section)),
            structured=passage.doc_id.startswith("wikidata:"),
        )
        # Before the first sentence of a passage the subject is the section's, or the document's own when
        # the whole document is about the landmark.
        previous = _Reference(
            about=section_names, subject=section_names or passage.scope == SourceScope.LANDMARK.value
        )
        for sentence in source_sentences(passage.text):
            reference = _reference(sentence, scope, context, previous)
            # ... or a statement of a guide entry that the question itself asks about by name.
            usable = (
                not related
                or reference.named
                or listing_named_by_question(sentence.listing, sentence.text, profile)
            )
            if usable and sentence.is_complete and not sentence.is_listing_head:
                candidate = _match(passage, rank, sentence, context, scope, reference)
                joined = None if related else sentence.with_previous()
                if (candidate is None or not candidate.strict) and joined is not None:
                    # The pair is about whatever the first of its two sentences is about.
                    pair = (
                        _match(passage, rank, joined, context, scope, previous)
                        if len(joined.text) <= _MAX_JOINED_CHARS
                        else None
                    )
                    if pair is not None and (candidate is None or pair.strict):
                        candidate = pair
                if candidate is not None:
                    if scope_conflict(context.question_scope, candidate.scope, quantity=profile.quantity):
                        skipped.wider_scope_figure = True  # a figure for the site, asked for the monument
                    else:
                        found.append(candidate)
            previous = reference
    if profile.live_required:
        # Live information is not in an offline corpus. A dated statement may still be quoted for what it
        # says, but whether something is open today is exactly what such a statement cannot establish.
        status = profile.intent is QuestionIntent.OPENING_STATUS
        found = [] if status else [item for item in found if item.sentence.updated is not None]
    return found, skipped


@dataclass(frozen=True, slots=True)
class _PassageScope:
    own: bool
    """The passage comes from a document about the landmark or its site."""
    section_names: bool
    fringe: bool
    structured: bool


def _reference(
    sentence: SourceSentence, scope: _PassageScope, context: _Context, previous: _Reference
) -> _Reference:
    """Whether the sentence concerns the landmark, and whether the landmark is its subject. A sentence of
    the landmark's own guide listing is about it. A sentence that opens with a pronoun or participle has
    the subject of the sentence before it, whatever it mentions later (``It runs between the masonry and
    the core body of the Sphinx`` is about a passage, not the Sphinx). A sentence that names the landmark
    has it as subject unless the name is the object of a phrase, stands in brackets or is a possessive
    (``the Sphinx's nose``). ``The temple ...`` in the landmark's own document counts as naming it."""
    landmark_id, aliases = context.landmark_id, context.aliases
    named = _names(sentence.text, landmark_id, aliases) or context.names.names_monument(sentence.text)
    if sentence.listing:
        own = _is_alias(sentence.listing, landmark_id, aliases)
        return _Reference(own, own, named)
    if sentence.leads_with_reference:
        return _Reference(named or previous.about, previous.subject, named)
    if named:
        subject = scope.structured or _mention_is_subject(sentence.text, context)
        return _Reference(True, subject, True)
    generic = (scope.own or scope.section_names) and bool(_GENERIC_SUBJECT.match(sentence.text))
    return _Reference(generic, generic)


def _mention_is_subject(text: str, context: _Context) -> bool:
    """Whether a mention of the landmark (by any alias or by its own short form) stands where a subject
    does: not after a preposition, not inside brackets. A possessive or plural mention is not found here,
    so a statement about something *of* the landmark does not have it as subject."""
    tables = [context.names.individual, *([context.aliases] if context.aliases is not None else [])]
    normalised = AliasTable.normalised(text)
    for table in tables:
        position = table.first_mention(text, context.landmark_id)
        if position is None:
            continue
        before = normalised[:position]
        if before.count("(") <= before.count(")") and not _OBJECT_POSITION.search(before):
            return True
    return False


def _match(
    passage: TextEvidence,
    rank: int,
    sentence: SourceSentence,
    context: _Context,
    scope: _PassageScope,
    reference: _Reference,
) -> _Candidate | None:
    profile, landmark_id, aliases = context.profile, context.landmark_id, context.aliases
    stems = frozenset(content_stems(sentence.context))
    section_stems = frozenset(content_stems(passage.section))
    foreign_listing = bool(sentence.listing) and not _is_alias(sentence.listing or "", landmark_id, aliases)
    about = reference.about or ((scope.own or scope.section_names) and not foreign_listing)
    entities = profile.entity_terms
    covered_entities = [term for term in entities if term_covered(term, stems)]
    if not about and not (entities and len(covered_entities) == len(entities)):
        return None  # a sentence about something else, which the question did not ask about
    if profile.conditioned and not supports_condition(sentence.context, profile):
        return None  # it does not state the day, month or season the question is conditioned on

    required = profile.required_terms
    # Names and numbers have to stand in the sentence itself. What the question asks about them may also be
    # said by the heading the sentence stands under ("Relocation"), but only for a sentence that itself
    # names the landmark: a heading alone does not make every sentence under it an answer.
    headed = reference.named and not sentence.listing
    covered = [
        term
        for term in required
        if term_covered(term, stems)
        or (headed and term not in entities and term_covered(term, section_stems))
    ]
    missing_entities = tuple(term for term in entities if term not in covered_entities)
    plain = [term for term in required if term not in entities]
    plain_covered = [term for term in plain if term in covered]
    if plain and not plain_covered:
        return None  # it shares names or numbers with the question, but not what is asked about them
    if any(not any(covers(cue, stems) for cue in group) for group in profile.cue_groups):
        return None
    subject = reference.subject and _subject_position_ok(sentence, profile, landmark_id, aliases, scope)
    normalised = AliasTable.normalised(sentence.text)
    defining = False
    if profile.defines_entity:
        defining = _defines(normalised, _first_stem_position(normalised, profile.soft_terms))
        if not defining or not all(term_covered(term, stems) for term in profile.soft_terms):
            return None
    elif profile.wants_definition:
        anchor = _first_stem_position(normalised, entities) if entities else (0 if subject else None)
        defining = _defines(normalised, anchor)

    if profile.intent is QuestionIntent.LOCATION and not states_location(sentence.text):
        return None
    if profile.intent is QuestionIntent.OPENING_STATUS and not states_opening(sentence.text):
        return None  # a price or a route in the landmark's listing says nothing about opening
    types = satisfied_types(sentence.text, profile.answer_types)
    values = answer_values(sentence.text, profile)
    if profile.intent is QuestionIntent.DIMENSION:
        if not values and not (required and len(covered) == len(required) and has_measure(sentence.text)):
            return None
    elif profile.wants_agent:
        if not names_builder(sentence.text):
            return None
    elif profile.agent_terms:
        verbs = sorted(frozenset().union(*(synonyms(term) for term in profile.agent_terms)))
        if not names_doer(sentence.text, verbs):
            return None
    elif AnswerType.NUMBER in profile.answer_types and required:
        if not number_near(sentence.text, profile.counted_terms):
            return None  # no number counts what the question asks the number of
    elif profile.answer_types and not types:
        return None

    typed_only = not required and not profile.defines_entity
    if typed_only and not _typed_only_ok(sentence, profile, subject, defining, scope, foreign_listing):
        return None

    strict = len(covered) >= required_count(len(required)) and not missing_entities
    if not strict:
        relaxed = (
            profile.names_identified
            and bool(missing_entities)
            and about
            and subject
            and (bool(plain_covered) or bool(profile.cue_groups))
            and len(plain_covered) >= required_count(len(plain))
        )
        if not relaxed:
            return None
    statement = quote_scope(passage.text, sentence.text, context.names, listing=sentence.listing)
    return _Candidate(
        passage=passage,
        rank=rank,
        sentence=sentence,
        covered=len(covered),
        types=len(types) + len(values),
        subject=subject,
        defining=defining,
        fringe=scope.fringe,
        missing_entities=missing_entities,
        values=values,
        strict=strict,
        scope=statement,
        scope_fits=context.question_scope is not QuestionScope.INDIVIDUAL
        or statement is StatementScope.MONUMENT,
        reasoned=not profile.wants_reason or states_reason(sentence.text),
    )


def _typed_only_ok(
    sentence: SourceSentence,
    profile: QuestionProfile,
    subject: bool,
    defining: bool,
    scope: _PassageScope,
    foreign_listing: bool,
) -> bool:
    """With no question terms left, the kind of answer alone would match too much: the landmark has to be the
    subject, fringe sections are skipped, hours and prices come from the landmark's own guide listing or a
    sentence that says what the time or amount is for, and a bare synonym cue answers nothing."""
    if scope.fringe or foreign_listing:
        return False
    if profile.intent in _LISTING_INTENTS:
        if sentence.listing:
            return True  # the landmark's own listing (a foreign one was excluded above)
        return subject and bool(_VISITOR_CUE.search(sentence.text))
    if profile.intent is QuestionIntent.DEFINITION:
        return subject and defining
    if not profile.answer_types and profile.intent is not QuestionIntent.DIMENSION:
        return False
    return subject


def _subject_position_ok(
    sentence: SourceSentence,
    profile: QuestionProfile,
    landmark_id: str,
    aliases: AliasTable | None,
    scope: _PassageScope,
) -> bool:
    """A sentence that names the landmark only after the verb the question is about has another subject
    (``Amenhotep II built a temple near the Sphinx``); structured statements and listings are exempt."""
    if scope.structured or sentence.listing or not profile.cue_groups or aliases is None:
        return True
    position = aliases.first_mention(sentence.text, landmark_id)
    cue_at = _first_cue_position(aliases.normalised(sentence.text), profile.cue_groups)
    if position is not None and cue_at is not None:
        return position < cue_at
    return True


def _first_cue_position(normalised: str, groups: Sequence[frozenset[str]]) -> int | None:
    cues = frozenset().union(*groups)
    for found in _WORD.finditer(normalised):
        stem = content_stems(found.group(0))
        if stem and any(covers(cue, stem) for cue in cues):
            return found.start()
    return None


def _first_stem_position(normalised: str, terms: Sequence[str]) -> int | None:
    """Offset of the first word of ``normalised`` whose stem is one of ``terms``."""
    wanted = set(terms)
    for found in _WORD.finditer(normalised):
        if match_stem(found.group(0)) in wanted:
            return found.start()
    return None


def _defines(normalised: str, subject_at: int | None) -> bool:
    """A defining sentence has its subject near the start and "is a / was the ..." soon after it."""
    if subject_at is None or subject_at > _MAX_SUBJECT_OFFSET:
        return False
    copula = _COPULA.search(normalised, subject_at)
    return copula is not None and copula.start() - subject_at <= _MAX_COPULA_DISTANCE


def _names(text: str, landmark_id: str, aliases: AliasTable | None) -> bool:
    return bool(text) and aliases is not None and aliases.names(text, landmark_id)


def _is_alias(text: str, landmark_id: str, aliases: AliasTable | None) -> bool:
    return bool(text) and aliases is not None and aliases.is_alias(text, landmark_id)


def own_listing_chunks(
    chunks: Iterable[CorpusChunk], aliases: AliasTable | None
) -> dict[str, tuple[CorpusChunk, ...]]:
    """Per landmark, the corpus chunks that hold a travel-guide listing headed by one of the landmark's own
    names. Hours and prices are stated there in a form that shares no word with a question about them
    (``Daily 9AM-8PM``), so the pipeline consults these chunks for such questions by rule."""
    found: dict[str, list[CorpusChunk]] = {}
    for chunk in chunks:
        sentences = source_sentences(chunk.text)
        if any(item.listing and _is_alias(item.listing, chunk.landmark_id, aliases) for item in sentences):
            found.setdefault(chunk.landmark_id, []).append(chunk)
    return {landmark_id: tuple(items) for landmark_id, items in found.items()}


CORE_FACT_INTENTS: Final = frozenset(
    {
        QuestionIntent.DEFINITION,
        QuestionIntent.LOCATION,
        QuestionIntent.BUILD_DATE,
        QuestionIntent.BUILDER,
        QuestionIntent.DIMENSION,
    }
)
"""Questions whose answer normally stands in the opening of the landmark's own documents."""
VISITOR_FACT_INTENTS: Final = _LISTING_INTENTS
"""Questions whose answer normally stands in the landmark's own guide listing."""


# --- selection ----------------------------------------------------------------------------------------------


def _select(candidates: Sequence[_Candidate], profile: QuestionProfile, max_claims: int) -> list[_Candidate]:
    """The best candidate, then a statement that disagrees with it on the asked value if one exists, then
    statements that answer the question as fully as the best one does, from another document first and
    another passage after that. A statement that matches the question less fully than the best one, repeats
    it almost word for word, or gives no reason for a *why* question is not added."""
    ranked = sorted(candidates, key=lambda candidate: candidate.order)
    if not ranked:
        return []
    best = ranked[0]
    chosen = [best]
    rest = [item for item in ranked[1:] if item.strict == best.strict]
    conflicting = next((item for item in rest if values_disagree(best.values, item.values)), None)
    if conflicting is not None and max_claims > 1:
        chosen.append(conflicting)
    peers = [item for item in rest if best.strict and _as_complete(item, best, profile)]
    for same_document in (False, True):
        for item in peers:
            if len(chosen) >= max_claims:
                break
            if item in chosen or any(
                near_duplicate(item.sentence.text, taken.sentence.text) for taken in chosen
            ):
                continue
            taken_documents = {taken.passage.doc_id for taken in chosen}
            taken_passages = {taken.passage.chunk_id for taken in chosen}
            fresh = (
                item.passage.chunk_id not in taken_passages
                if same_document
                else item.passage.doc_id not in taken_documents
            )
            if fresh:
                chosen.append(item)
    return chosen[:max_claims]


def _with_contradiction(
    chosen: list[_Candidate], passages: Sequence[TextEvidence], context: _Context, max_claims: int
) -> list[_Candidate]:
    """Look for a contradicting value beyond the statements that share the question's wording. When the
    best statement gives a value of the landmark itself ("The monument is 73 m long from paw to tail"),
    another statement about the landmark that gives a different value of the same kind contradicts it even
    if it uses none of the question's other words ("a single block 45 m long"). It is then shown beside the
    best one, so a disputed value is never presented as settled."""
    if not chosen or max_claims < 2 or not context.profile.required_terms:  # noqa: PLR2004 - a pair
        return chosen
    best = chosen[0]
    if (
        not best.values
        or not best.subject
        or any(values_disagree(best.values, item.values) for item in chosen)
    ):
        return chosen
    bare = dataclasses.replace(context.profile, required_terms=(), entity_terms=(), entity_names=())
    others, _skipped = _candidates(passages, dataclasses.replace(context, profile=bare))
    for other in sorted(others, key=lambda candidate: candidate.order):
        if other.passage.chunk_id != best.passage.chunk_id and values_disagree(best.values, other.values):
            return [best, other]
    return chosen


def _as_complete(item: _Candidate, best: _Candidate, profile: QuestionProfile) -> bool:
    """A further statement has to answer the question as fully as the best one."""
    return (
        item.covered >= best.covered
        and item.types >= best.types
        and (item.defining or not best.defining)
        and (item.reasoned or not profile.wants_reason)
    )


def _support(
    candidate: _Candidate, chosen: Sequence[_Candidate], candidates: Sequence[_Candidate], context: _Context
) -> _Support:
    """Retrieved statements that agree with a chosen one from another publisher, and chosen statements that
    contradict it. Only statements that themselves answer the question are compared."""
    exclude = landmark_stems(context.landmark_id, context.aliases)
    publisher = _publisher(candidate.passage, context.sources)
    agreeing: list[str] = []
    for other in candidates:
        other_id = other.passage.chunk_id
        if not other.strict or other_id == candidate.passage.chunk_id or other_id in agreeing:
            continue
        separate = independent(
            publisher,
            _publisher(other.passage, context.sources),
            candidate.sentence.text,
            other.sentence.text,
        )
        if separate and statements_agree(
            candidate.sentence.text, other.sentence.text, context.profile, exclude
        ):
            agreeing.append(other_id)
    opposing = [
        other.passage.chunk_id
        for other in chosen
        if other is not candidate and values_disagree(candidate.values, other.values)
    ]
    return _Support(tuple(agreeing[:_MAX_CORROBORATION]), tuple(dict.fromkeys(opposing)))


def _publisher(passage: TextEvidence, sources: Mapping[str, SourceInfo]) -> str:
    info = sources.get(passage.doc_id)
    return info.publisher if info is not None else ""


# --- emission -----------------------------------------------------------------------------------------------


def _emit(
    draft: _Draft, candidate: _Candidate, context: _Context, support: _Support, stale: list[str]
) -> None:
    sentence = candidate.sentence
    limit = _MAX_JOINED_CHARS if sentence.joined else _MAX_QUOTE_CHARS
    quote = sentence.text if len(sentence.text) <= limit else sentence.text[:limit].rsplit(" ", 1)[0]
    if not contains_quote(candidate.passage.text, quote):
        return
    stale_label = _emit_statement(
        draft, candidate.passage, sentence, quote, context, support, visitor=context.profile.time_sensitive
    )
    if stale_label is not None:
        stale.append(stale_label)


def _emit_statement(
    draft: _Draft,
    passage: TextEvidence,
    sentence: SourceSentence,
    quote: str,
    context: _Context,
    support: _Support,
    *,
    visitor: bool,
) -> str | None:
    """Add one source statement; returns the source's date label when the statement is too old to quote."""
    info = context.sources.get(passage.doc_id)
    time_sensitive = visitor or is_visitor_statement(quote)
    as_of: str | None = None
    if time_sensitive:
        stamp = sentence.updated
        if stamp is not None:
            limit = context.settings.visitor_info_max_age_days
            if context.today is not None and stamp.age_days(context.today) > limit:
                return stamp.label
            as_of = stamp.label
        elif info is not None and info.retrieved_date:
            as_of = info.retrieved_date
    label = draft.text_label(passage.chunk_id)
    attribution = f'{info.publisher}, "{info.title}"' if info is not None else "A cited source"
    entry = f' (entry "{sentence.listing}")' if sentence.listing else ""
    excerpt = " (excerpt)" if len(quote) < len(sentence.text) else ""
    if not time_sensitive:
        verb = f"states{excerpt}"
    elif sentence.updated is not None:
        verb = f"stated, as last updated {as_of}"
    elif as_of is not None:
        verb = f"stated, in the revision retrieved on {as_of} (the source gives no update date)"
    else:
        verb = "stated (undated)"
    text = plain_text(f'{attribution}{entry} {verb}: "{quote}" [{label}]')
    kind = info.source_class if info is not None else SourceClass.UNKNOWN
    draft.add(
        AnswerClaim(
            ClaimKind.SOURCE_STATEMENT,
            text,
            draft.landmark.id,
            (label,),
            quote=quote,
            listing=sentence.listing,
            time_sensitive=time_sensitive,
            as_of=as_of,
            disputed=bool(support.contradicted_by),
            scope=quote_scope(passage.text, quote, context.names, listing=sentence.listing).value,
            source_doc_ids=(passage.doc_id,),
            source_class=kind.value,
            corroborated_by=support.corroborated_by,
            contradicted_by=support.contradicted_by,
        ),
        [passage.chunk_id],
    )
    return None


def _question_notices(
    draft: _Draft,
    context: _Context,
    chosen: Sequence[_Candidate],
    stale: Sequence[str],
    skipped: _Skipped,
) -> None:
    profile, landmark = context.profile, context.landmark
    source_claims = [claim for claim in draft.claims if claim.kind is ClaimKind.SOURCE_STATEMENT]
    if profile.comparison:
        draft.notice(
            COMPARISON,
            "The question asks for a comparison; only what a source itself states is quoted, and no "
            "comparison is computed.",
            lead=True,
        )
    if stale:
        draft.notice(
            STALE_EVIDENCE,
            f"A source statement on this was last updated {_join(sorted(set(stale)))}; it is too old to "
            "quote as visitor information.",
        )
    if not source_claims:
        if skipped.wider_scope_figure:
            draft.notice(
                FIGURE_WITHHELD,
                f"The retrieved sources state a figure only for {_wider(context)}, not for the "
                f"{landmark.name_en} alone, so it is not quoted as an answer.",
            )
        draft.notice(
            QUESTION_UNANSWERED,
            f"The retrieved sources for the {landmark.name_en} do not state an answer to this question, so "
            "none is given.",
        )
    else:
        missing = sorted({term for item in chosen for term in item.missing_entities})
        if missing and not any(item.strict for item in chosen):
            shown = _join([profile.entity_name(term)[:_MAX_ENTITY_CHARS] for term in missing])
            draft.notice(
                PREMISE_UNCONFIRMED,
                f"The quoted statements do not mention {shown}; the retrieved sources do not confirm that "
                "part of the question.",
                lead=True,
            )
        if any(claim.disputed for claim in source_claims):
            draft.notice(
                CONFLICTING_SOURCES,
                "The retrieved sources give different values; each is shown as its source states it and "
                "none is endorsed.",
                lead=True,
            )
        _scope_notice(draft, context)
        if any(claim.time_sensitive for claim in source_claims):
            _time_sensitive_notice(draft)
    if profile.live_required:
        draft.notice(
            LIVE_UNAVAILABLE,
            "This service answers from an offline corpus and has no live information such as today's "
            "opening status, current prices, weather or crowds.",
        )


def _scope_notice(draft: _Draft, context: _Context) -> None:
    """Say so when a statement about the site is quoted for a question about the monument."""
    if context.question_scope is not QuestionScope.INDIVIDUAL:
        return
    if any(claim.scope == StatementScope.SITE.value for claim in draft.claims):
        draft.notice(
            WIDER_SCOPE,
            f"A quoted statement describes {_wider(context)} rather than the {context.landmark.name_en} "
            "alone.",
            lead=True,
        )


def _wider(context: _Context) -> str:
    label = context.names.site_label
    return f"{label} as a whole (the site or several monuments together)" if label else "the site as a whole"


def _time_sensitive_notice(draft: _Draft) -> None:
    draft.notice(
        TIME_SENSITIVE,
        "Opening hours, prices and access rules change: these are dated source statements, not current "
        "information, so check an official source before visiting.",
    )


def _status(draft: _Draft, *, asked: bool) -> AnswerStatus:
    if not draft.has_source_claims():
        return AnswerStatus.UNANSWERED if asked else _caveated(draft)
    return _caveated(draft)


def _caveated(draft: _Draft) -> AnswerStatus:
    codes = {notice.code for notice in draft.notices}
    return AnswerStatus.QUALIFIED if codes & CAVEAT_CODES else AnswerStatus.ANSWERED


def _join(items: Sequence[str]) -> str:
    listed = [item for item in items if item]
    if len(listed) <= 1:
        return "".join(listed)
    return ", ".join(listed[:-1]) + " and " + listed[-1]


__all__ = [
    "CAVEAT_CODES",
    "COMPARISON",
    "CONFLICTING_SOURCES",
    "CORE_FACT_INTENTS",
    "FIGURE_WITHHELD",
    "INSTRUCTION_QUESTION",
    "LIVE_UNAVAILABLE",
    "LOW_CONFIDENCE_NOTICE",
    "OTHER_LANDMARK",
    "PREMISE_UNCONFIRMED",
    "QUESTION_UNANSWERED",
    "STALE_EVIDENCE",
    "SUSPICIOUS_PASSAGE",
    "TIME_SENSITIVE",
    "UNCATALOGUED_SOURCE",
    "VALUE_TOLERANCE",
    "VERIFICATION_WITHHELD",
    "VISITOR_FACT_INTENTS",
    "WIDER_SCOPE",
    "AnswerConfig",
    "generate_answer",
    "own_listing_chunks",
    "values_disagree",
]
