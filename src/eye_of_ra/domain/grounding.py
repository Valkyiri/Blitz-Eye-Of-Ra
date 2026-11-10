"""Claim verification (AC-8 to AC-10, AC-13; Milestone 8 brief §5 and the correction brief §5).

``verify_claims`` checks every typed claim of an answer against the evidence pack, independently of how the
answer was produced: it takes the answer, the question, the pack and the registry, and re-derives what it
checks from the cited evidence. It answers six separate questions about each claim and never merges them
into one flag:

A. **citation validity**: do the citation labels resolve to evidence of the right kind in the pack, from a
   document of the pinned source catalogue with valid provenance?
B. **verbatim integrity**: is the quotation in the cited passage word for word, and does the sentence add
   nothing to it but the attribution, the source's date and the label?
C. **entity and scope support**: is the evidence about the identified landmark, and is the statement about
   the monument or about its site as the claim says? A count or measure stated for the site does not
   support a claim about the monument.
D. **question relevance**: does the quotation hold the kind of answer the question asks for (a date, a
   measure, a doer, a place) and mention what the question asks about?
E. **temporal support**: does visitor information carry the date its source gives, is it recent enough,
   and does it state the day, month or season a question is conditioned on?
F. **factual support**: how far do the retrieved sources bear the statement out: corroborated by an
   independent publisher, stated by a single source, or disputed? An undisclosed disagreement fails.

A claim that fails any of A to E, or misstates F, is rejected and ``enforce`` removes it; a failed
identification makes the answer an abstention, so a defect in a generator fails closed.

These are rule checks. A passed check means the rule found no defect, not that a person would agree: A and
B are exact; C, D and E are word-level approximations of scope, relevance and time; F compares only the
passages that were retrieved, from sources none of which is primary or official. That a statement is true
is never established here. AC-10 to AC-12 still require the human audit.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answer_generation import (
    CONFLICTING_SOURCES,
    QUESTION_UNANSWERED,
    TIME_SENSITIVE,
    VERIFICATION_WITHHELD,
    AnswerConfig,
)
from eye_of_ra.domain.answers import (
    AnswerClaim,
    AnswerNotice,
    AnswerStatus,
    Citation,
    ClaimKind,
    GroundedAnswer,
)
from eye_of_ra.domain.corroboration import (
    FactualSupport,
    answer_values,
    independent,
    statements_agree,
    values_disagree,
)
from eye_of_ra.domain.errors import ValidationIssue
from eye_of_ra.domain.evidence import EvidencePack, ImageEvidence, TextEvidence
from eye_of_ra.domain.fusion import ensure_related_annotation
from eye_of_ra.domain.question_analysis import (
    AnswerType,
    QuestionIntent,
    QuestionProfile,
    analyse_question,
    content_stems,
    covers,
    has_clock_time,
    has_measure,
    has_money,
    has_number,
    is_visitor_statement,
    landmark_stems,
    listing_named_by_question,
    names_builder,
    names_doer,
    number_near,
    satisfied_types,
    states_location,
    states_opening,
    supports_condition,
    synonyms,
    term_covered,
)
from eye_of_ra.domain.recognition import Identified
from eye_of_ra.domain.safety import text_risks
from eye_of_ra.domain.source_statements import (
    SourceClass,
    SourceInfo,
    collapse,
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

FABRICATED: Final = "ANS-FABRICATED"
UNCITED: Final = "ANS-UNCITED"
INVALID_CITATION: Final = "ANS-INVALID-CITATION"
MALFORMED_CITATION: Final = "ANS-MALFORMED-CITATION"
WRONG_EVIDENCE_TYPE: Final = "ANS-WRONG-EVIDENCE-TYPE"
EVIDENCE_METADATA: Final = "ANS-EVIDENCE-METADATA"
UNKNOWN_SOURCE: Final = "ANS-UNKNOWN-SOURCE"
SOURCE_MISSTATED: Final = "ANS-SOURCE-MISSTATED"
QUOTE_NOT_IN_SOURCE: Final = "ANS-QUOTE-NOT-IN-SOURCE"
UNSUPPORTED_FRAMING: Final = "ANS-UNSUPPORTED-FRAMING"
UNSAFE_TEXT: Final = "ANS-UNSAFE-TEXT"
CROSS_LANDMARK: Final = "ANS-CROSS-LANDMARK"
IDENTITY_MISMATCH: Final = "ANS-IDENTITY-MISMATCH"
OVERCLAIM: Final = "ANS-OVERCLAIMED-IDENTIFICATION"
SCOPE_MISMATCH: Final = "ANS-SCOPE-MISMATCH"
SCOPE_MISSTATED: Final = "ANS-SCOPE-MISSTATED"
NOT_RESPONSIVE: Final = "ANS-NOT-RESPONSIVE"
UNDATED_VISITOR_INFO: Final = "ANS-UNDATED-VISITOR-INFO"
STALE: Final = "ANS-STALE-VISITOR-INFO"
CONDITION_UNSUPPORTED: Final = "ANS-CONDITION-UNSUPPORTED"
UNDISCLOSED_CONFLICT: Final = "ANS-UNDISCLOSED-CONFLICT"
UNSUPPORTED_AGREEMENT: Final = "ANS-UNSUPPORTED-AGREEMENT"

CITATION_VALIDITY: Final = "citation_validity"
VERBATIM_INTEGRITY: Final = "verbatim_integrity"
ENTITY_SCOPE: Final = "entity_scope"
QUESTION_RELEVANCE: Final = "question_relevance"
TEMPORAL_SUPPORT: Final = "temporal_support"
FACTUAL_SUPPORT: Final = "factual_support"
DIMENSIONS: Final = (
    CITATION_VALIDITY,
    VERBATIM_INTEGRITY,
    ENTITY_SCOPE,
    QUESTION_RELEVANCE,
    TEMPORAL_SUPPORT,
    FACTUAL_SUPPORT,
)
DIMENSION_OF: Final[Mapping[str, str]] = {
    UNCITED: CITATION_VALIDITY,
    INVALID_CITATION: CITATION_VALIDITY,
    MALFORMED_CITATION: CITATION_VALIDITY,
    WRONG_EVIDENCE_TYPE: CITATION_VALIDITY,
    EVIDENCE_METADATA: CITATION_VALIDITY,
    UNKNOWN_SOURCE: CITATION_VALIDITY,
    SOURCE_MISSTATED: CITATION_VALIDITY,
    QUOTE_NOT_IN_SOURCE: VERBATIM_INTEGRITY,
    UNSUPPORTED_FRAMING: VERBATIM_INTEGRITY,
    UNSAFE_TEXT: VERBATIM_INTEGRITY,
    CROSS_LANDMARK: ENTITY_SCOPE,
    IDENTITY_MISMATCH: ENTITY_SCOPE,
    OVERCLAIM: ENTITY_SCOPE,
    SCOPE_MISMATCH: ENTITY_SCOPE,
    SCOPE_MISSTATED: ENTITY_SCOPE,
    NOT_RESPONSIVE: QUESTION_RELEVANCE,
    UNDATED_VISITOR_INFO: TEMPORAL_SUPPORT,
    STALE: TEMPORAL_SUPPORT,
    CONDITION_UNSUPPORTED: TEMPORAL_SUPPORT,
    UNDISCLOSED_CONFLICT: FACTUAL_SUPPORT,
    UNSUPPORTED_AGREEMENT: FACTUAL_SUPPORT,
}
"""Which of the six questions an issue code answers "no" to."""

_LABEL: Final = re.compile(r"\[(V[1-9]\d*|T[1-9]\d*)\]")
_BRACKETED: Final = re.compile(r"\[[^\]\[]{0,24}\]")
_DOC_REVISION: Final = re.compile(r"^[a-z]+:.+@\d+$")
_WEAK_MATCH_WORDING: Final = "may show"
_MAX_REASON_ISSUES: Final = 3


class Check(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_APPLICABLE = "not_applicable"


class ClaimOutcome(StrEnum):
    ACCEPTED = "accepted"
    QUALIFIED = "qualified"
    """Kept, with a stated reservation: dated visitor information, a disputed value, or a statement about
    the site quoted for the monument."""
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ClaimVerdict:
    """The verification result of one claim: one result per question, the level of factual support, the
    scope the evidence gives the statement, and the reason for the outcome in words."""

    index: int
    kind: ClaimKind
    citation_validity: Check
    verbatim_integrity: Check
    entity_scope: Check
    question_relevance: Check
    temporal_support: Check
    factual_support: FactualSupport
    outcome: ClaimOutcome
    reason: str
    scope: str | None = None
    issues: tuple[ValidationIssue, ...] = ()

    @property
    def rejected(self) -> bool:
        return self.outcome is ClaimOutcome.REJECTED

    def as_dict(self) -> dict[str, str | None]:
        """The six results, the outcome and the reason, for an interface or a report."""
        return {
            CITATION_VALIDITY: self.citation_validity.value,
            VERBATIM_INTEGRITY: self.verbatim_integrity.value,
            ENTITY_SCOPE: self.entity_scope.value,
            QUESTION_RELEVANCE: self.question_relevance.value,
            TEMPORAL_SUPPORT: self.temporal_support.value,
            FACTUAL_SUPPORT: self.factual_support.value,
            "outcome": self.outcome.value,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class VerificationReport:
    """One verdict per claim plus issues that concern the answer as a whole."""

    verdicts: tuple[ClaimVerdict, ...] = ()
    answer_issues: tuple[ValidationIssue, ...] = ()

    @property
    def issues(self) -> tuple[ValidationIssue, ...]:
        return (*self.answer_issues, *(issue for verdict in self.verdicts for issue in verdict.issues))

    @property
    def rejected(self) -> tuple[int, ...]:
        return tuple(verdict.index for verdict in self.verdicts if verdict.rejected)

    @property
    def ok(self) -> bool:
        return not self.issues

    def kept(self) -> tuple[ClaimVerdict, ...]:
        """Verdicts of the claims ``enforce`` keeps, in answer order (empty when the answer is withdrawn)."""
        if self.answer_issues or any(
            verdict.rejected and verdict.kind is not ClaimKind.SOURCE_STATEMENT for verdict in self.verdicts
        ):
            return ()
        return tuple(verdict for verdict in self.verdicts if not verdict.rejected)


@dataclass(frozen=True, slots=True)
class _Case:
    """Everything the checks of one answer read."""

    answer: GroundedAnswer
    decision: Identified
    landmark: Landmark
    profile: QuestionProfile
    names: LandmarkNames
    question_scope: QuestionScope
    visual: Mapping[str, ImageEvidence]
    text: Mapping[str, TextEvidence]
    asked: Sequence[str]
    sources: Mapping[str, SourceInfo]
    aliases: AliasTable | None
    today: date | None
    settings: AnswerConfig
    registry: LandmarkRegistry

    @property
    def asked_question(self) -> bool:
        return self.profile.intent is not QuestionIntent.OVERVIEW


def verify_claims(
    answer: GroundedAnswer,
    pack: EvidencePack,
    registry: LandmarkRegistry,
    *,
    question: str | None = None,
    aliases: AliasTable | None = None,
    asked_landmarks: Sequence[str] = (),
    sources: Mapping[str, SourceInfo] | None = None,
    today: date | None = None,
    config: AnswerConfig | None = None,
) -> VerificationReport:
    """Check every claim of ``answer`` against ``pack``; see the module docstring for the six questions.
    ``question`` is the question the answer was given for (``None`` for an overview); ``sources`` is the
    pinned source catalogue, and when it is given a citation of a document outside it is invalid."""
    identified = pack.identified_landmark_id
    if answer.abstained:
        if answer.sentences or answer.claims or answer.citations:
            return VerificationReport((), (_issue(FABRICATED, "an abstained answer carries sentences"),))
        return VerificationReport()
    if identified is None or not isinstance(pack.decision, Identified):
        return VerificationReport((), (_issue(FABRICATED, "an answer was given for an unknown image"),))
    if not answer.claims:
        return VerificationReport((), (_issue(UNCITED, "the answer carries no typed claims"),))
    landmark = registry.landmark(identified)
    if landmark is None:
        return VerificationReport((), (_issue(IDENTITY_MISMATCH, "the landmark is not in the registry"),))

    names = landmark_names(registry, landmark, aliases)
    case = _Case(
        answer=answer,
        decision=pack.decision,
        landmark=landmark,
        profile=analyse_question(question, identified, aliases),
        names=names,
        question_scope=question_scope(question, names),
        visual={item.image_id: item for item in pack.visual},
        text={item.chunk_id: item for item in ensure_related_annotation(pack.text, identified, aliases)},
        asked=tuple(asked_landmarks),
        sources=sources or {},
        aliases=aliases,
        today=today,
        settings=config or AnswerConfig(),
        registry=registry,
    )
    undisclosed = _undisclosed_conflicts(answer, case.profile)
    verdicts = tuple(
        _verdict(case, index, claim, index in undisclosed) for index, claim in enumerate(answer.claims)
    )
    answer_issues: list[ValidationIssue] = []
    if not any(claim.kind is ClaimKind.IDENTIFICATION for claim in answer.claims):
        answer_issues.append(_issue(IDENTITY_MISMATCH, "the answer states facts without an identification"))
    return VerificationReport(verdicts, tuple(answer_issues))


def enforce(answer: GroundedAnswer, report: VerificationReport) -> GroundedAnswer:
    """The answer with rejected claims removed. If the answer as a whole or its identification fails, the
    result is an abstention; if every source statement is removed, the question counts as unanswered."""
    if report.ok or (answer.abstained and not report.issues):
        return answer
    failed = set(report.rejected)
    identification_failed = any(
        answer.claims[index].kind is not ClaimKind.SOURCE_STATEMENT
        for index in failed
        if index < len(answer.claims)
    )
    if report.answer_issues or identification_failed or not answer.claims:
        return GroundedAnswer((), (), abstained=True, abstain_reason="The answer failed verification.")
    kept = [index for index in range(len(answer.claims)) if index not in failed]
    renumber = {old: new for new, old in enumerate(kept)}
    notices = [notice for notice in answer.notices if notice.code != QUESTION_UNANSWERED]
    notices.append(
        AnswerNotice(
            VERIFICATION_WITHHELD, "A statement that failed verification was withheld from this answer."
        )
    )
    claims = tuple(answer.claims[index] for index in kept)
    had_statements = bool(answer.source_claims())
    has_statements = any(claim.kind is ClaimKind.SOURCE_STATEMENT for claim in claims)
    status = AnswerStatus.QUALIFIED if has_statements or not had_statements else AnswerStatus.UNANSWERED
    return GroundedAnswer(
        tuple(answer.sentences[index] for index in kept),
        tuple(
            Citation(citation.label, citation.evidence_id, renumber[citation.sentence_index])
            for citation in answer.citations
            if citation.sentence_index in renumber
        ),
        abstained=False,
        lang=answer.lang,
        status=status,
        claims=claims,
        notices=tuple(notices),
        question_intent=answer.question_intent,
    )


# --- one claim ----------------------------------------------------------------------------------------------


def _verdict(case: _Case, index: int, claim: AnswerClaim, undisclosed: bool) -> ClaimVerdict:
    labels = case.answer.labels
    issues = _structure(claim, index, labels)
    cited = [labels[label] for label in claim.labels if label in labels]
    if claim.subject_landmark_id != case.landmark.id:
        issues.append(_issue(CROSS_LANDMARK, "claim is about another landmark", index))
    applicable = {CITATION_VALIDITY, VERBATIM_INTEGRITY, ENTITY_SCOPE}
    support = FactualSupport.NOT_ASSESSED
    scope: StatementScope | None = None
    reservations: list[str] = []
    if claim.kind is ClaimKind.SOURCE_STATEMENT:
        passages = [case.text[item] for item in cited if item in case.text]
        if len(passages) != len(cited) or not passages:
            issues.append(_issue(WRONG_EVIDENCE_TYPE, "a source statement must cite text evidence", index))
        issues.extend(_provenance(claim, index, passages, case))
        issues.extend(_verbatim(claim, index, passages, case))
        issues.extend(_entity(claim, index, passages, case))
        scope_issues, scope = _scope(claim, index, passages, case)
        issues.extend(scope_issues)
        if scope is StatementScope.SITE and case.question_scope is QuestionScope.INDIVIDUAL:
            reservations.append("it is about the site or several monuments, not the monument alone")
        if case.asked_question:
            applicable.add(QUESTION_RELEVANCE)
            issues.extend(_relevance(claim, index, passages, case))
        temporal_issues, dated = _temporal(claim, index, passages, case)
        issues.extend(temporal_issues)
        if dated:
            applicable.add(TEMPORAL_SUPPORT)
            reservations.append("it is dated visitor information, not current fact")
        agreement_issues, support = _factual(claim, index, passages, case, undisclosed)
        issues.extend(agreement_issues)
        if support is FactualSupport.DISPUTED:
            reservations.append("another retrieved source states a different value")
    else:
        images = [case.visual[item] for item in cited if item in case.visual]
        if len(images) != len(cited) or not images:
            issues.append(_issue(WRONG_EVIDENCE_TYPE, "identification must cite reference images", index))
        issues.extend(_identity(claim, index, images, case))
    return _conclude(index, claim, issues, applicable, support, scope, reservations)


def _conclude(
    index: int,
    claim: AnswerClaim,
    issues: Sequence[ValidationIssue],
    applicable: set[str],
    support: FactualSupport,
    scope: StatementScope | None,
    reservations: Sequence[str],
) -> ClaimVerdict:
    failed = {DIMENSION_OF.get(issue.code, CITATION_VALIDITY) for issue in issues}

    def result(dimension: str) -> Check:
        if dimension in failed:
            return Check.FAILED
        return Check.PASSED if dimension in applicable else Check.NOT_APPLICABLE

    if issues:
        outcome = ClaimOutcome.REJECTED
        shown = "; ".join(issue.message for issue in issues[:_MAX_REASON_ISSUES])
        reason = f"Rejected: {shown}."
    elif reservations:
        outcome = ClaimOutcome.QUALIFIED
        reason = f"Kept with a reservation: {'; '.join(reservations)}. {_support_reason(claim, support)}"
    else:
        outcome = ClaimOutcome.ACCEPTED
        reason = f"Accepted. {_support_reason(claim, support)}"
    return ClaimVerdict(
        index=index,
        kind=claim.kind,
        citation_validity=result(CITATION_VALIDITY),
        verbatim_integrity=result(VERBATIM_INTEGRITY),
        entity_scope=result(ENTITY_SCOPE),
        question_relevance=result(QUESTION_RELEVANCE),
        temporal_support=result(TEMPORAL_SUPPORT),
        factual_support=FactualSupport.UNSUPPORTED if FACTUAL_SUPPORT in failed else support,
        outcome=outcome,
        reason=reason.strip(),
        scope=scope.value if scope is not None else None,
        issues=tuple(issues),
    )


def _support_reason(claim: AnswerClaim, support: FactualSupport) -> str:
    if claim.kind is not ClaimKind.SOURCE_STATEMENT:
        return "It restates the recognition decision and cites reference photographs of that landmark."
    quoted = "The quotation is in the cited passage word for word"
    if support is FactualSupport.CORROBORATED:
        count = len(claim.corroborated_by)
        return (
            f"{quoted}; {count} retrieved passage{'s' if count != 1 else ''} from another publisher "
            "state the same value or name. This is agreement between sources, not proof."
        )
    if support is FactualSupport.DISPUTED:
        return f"{quoted}; it is shown as disputed and is not endorsed."
    if support is FactualSupport.SINGLE_SOURCE:
        return f"{quoted}; no other retrieved publisher states it, so it rests on this source alone."
    return f"{quoted}; agreement with other sources is not assessed for a statement that answers no question."


# --- A. citation validity -----------------------------------------------------------------------------------


def _structure(claim: AnswerClaim, index: int, labels: Mapping[str, str]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    outside = claim.text.replace(f'"{claim.quote}"', " ") if claim.quote else claim.text
    found = tuple(_LABEL.findall(outside))
    if not found or not claim.labels:
        issues.append(_issue(UNCITED, "factual sentence without citation", index))
    if set(found) != set(claim.labels) or any(
        token not in {f"[{label}]" for label in found} for token in _BRACKETED.findall(outside)
    ):
        issues.append(_issue(MALFORMED_CITATION, "citation labels are malformed or inconsistent", index))
    for label in claim.labels:
        if label not in labels:
            issues.append(_issue(INVALID_CITATION, f"label {label} does not resolve to pack evidence", index))
    if text_risks(claim.text):
        issues.append(_issue(UNSAFE_TEXT, "the sentence contains instruction-like or markup text", index))
    return issues


def _provenance(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], case: _Case
) -> list[ValidationIssue]:
    """The cited passages have valid provenance and belong to catalogued documents, and the claim records
    the documents and the kind of source it quotes as they are."""
    issues: list[ValidationIssue] = []
    for passage in passages:
        if not _provenance_ok(passage):
            issues.append(_issue(EVIDENCE_METADATA, f"{passage.chunk_id} lacks valid provenance", index))
        if case.sources and passage.doc_id not in case.sources:
            issues.append(
                _issue(UNKNOWN_SOURCE, f"{passage.chunk_id} is not from a catalogued document", index)
            )
    documents = {passage.doc_id for passage in passages}
    if passages and set(claim.source_doc_ids) != documents:
        issues.append(_issue(SOURCE_MISSTATED, "the claim does not record the documents it cites", index))
    classes = {_class_of(passage, case.sources).value for passage in passages}
    if passages and (claim.source_class is None or {claim.source_class} != classes):
        issues.append(_issue(SOURCE_MISSTATED, "the claim misstates the kind of source it cites", index))
    return issues


def _class_of(passage: TextEvidence, sources: Mapping[str, SourceInfo]) -> SourceClass:
    info = sources.get(passage.doc_id)
    return info.source_class if info is not None else SourceClass.UNKNOWN


def _provenance_ok(passage: TextEvidence) -> bool:
    return (
        passage.source_url.startswith(("https://", "http://"))
        and bool(passage.license.strip())
        and bool(passage.attribution_text.strip())
        and bool(_DOC_REVISION.match(passage.doc_id))
    )


# --- B. verbatim integrity ----------------------------------------------------------------------------------


def _verbatim(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], case: _Case
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    quote = claim.quote or ""
    if not quote or f'"{quote}"' not in claim.text:
        issues.append(_issue(QUOTE_NOT_IN_SOURCE, "the claim does not carry its quoted source text", index))
    if text_risks(quote):
        issues.append(_issue(UNSAFE_TEXT, "the quoted text is instruction-like or contains markup", index))
    for passage in passages:
        if text_risks(passage.text):
            issues.append(_issue(UNSAFE_TEXT, f"{passage.chunk_id} contains unsafe text", index))
        if quote and not contains_quote(passage.text, quote):
            issues.append(
                _issue(QUOTE_NOT_IN_SOURCE, f"{passage.chunk_id} does not contain the quote", index)
            )
        if claim.listing and not contains_quote(passage.text, claim.listing):
            issues.append(_issue(QUOTE_NOT_IN_SOURCE, f"{passage.chunk_id} has no such listing", index))
    issues.extend(_framing(claim, index, passages, case.sources))
    return issues


def _framing(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], sources: Mapping[str, SourceInfo]
) -> list[ValidationIssue]:
    """Outside the quotation a source statement may contain only the attribution, the listing name, the
    source's date and the citation label; any other digit would be a number the sources did not supply."""
    outside = claim.text.replace(f'"{claim.quote}"', " ") if claim.quote else claim.text
    allowed = [claim.listing or "", claim.as_of or "", *(f"[{label}]" for label in claim.labels)]
    for passage in passages:
        info = sources.get(passage.doc_id)
        if info is not None:
            allowed.extend((info.title, info.publisher))
    for fragment in sorted(allowed, key=len, reverse=True):
        if fragment:
            outside = outside.replace(fragment, " ")
    if re.search(r"\d", outside):
        return [
            _issue(UNSUPPORTED_FRAMING, "the framing of the quotation contains an unsourced number", index)
        ]
    return []


# --- C. entity and scope ------------------------------------------------------------------------------------


def _identity(
    claim: AnswerClaim, index: int, images: Sequence[ImageEvidence], case: _Case
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    decision = case.decision
    if any(item.landmark_id != decision.top.landmark_id for item in images):
        issues.append(_issue(CROSS_LANDMARK, "a cited reference image shows another landmark", index))
    if claim.kind is ClaimKind.IDENTIFICATION:
        if case.landmark.name_en not in claim.text:
            issues.append(
                _issue(IDENTITY_MISMATCH, "the sentence does not name the identified landmark", index)
            )
        weak = decision.confidence < case.settings.low_confidence
        if weak and _WEAK_MATCH_WORDING not in claim.text:
            issues.append(_issue(OVERCLAIM, "a weak match is stated as a certain identification", index))
    elif f"{decision.confidence:.2f}" not in claim.text:
        issues.append(_issue(IDENTITY_MISMATCH, "the stated confidence is not the decision's", index))
    return issues


def _entity(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], case: _Case
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    identified = case.landmark.id
    quote = claim.quote or ""
    for passage in passages:
        if passage.landmark_id != identified:
            issues.append(_issue(CROSS_LANDMARK, f"{passage.chunk_id} belongs to another landmark", index))
        named = bool(quote) and (
            case.names.names_monument(quote)
            or (case.aliases is not None and case.aliases.names(quote, identified))
        )
        named = named or listing_named_by_question(claim.listing, quote, case.profile)
        if set(passage.related_landmark_ids) - set(case.asked) and not named:
            # A passage about a related landmark supports a claim only through a sentence that itself names
            # the identified landmark, or a guide entry the question asks about by name.
            issues.append(
                _issue(
                    CROSS_LANDMARK, f"{passage.chunk_id} is about a related landmark not asked about", index
                )
            )
    return issues


def _scope(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], case: _Case
) -> tuple[list[ValidationIssue], StatementScope | None]:
    """Re-derive from the cited passage whether the quotation is about the monument or about its site, and
    reject a claim that records another scope or uses a site's figure for the monument."""
    quote = claim.quote or ""
    if not passages or not quote:
        return [], None
    derived = quote_scope(passages[0].text, quote, case.names, listing=claim.listing)
    issues: list[ValidationIssue] = []
    if claim.scope != derived.value:
        issues.append(
            _issue(SCOPE_MISSTATED, f"the evidence gives the statement the scope '{derived.value}'", index)
        )
    if case.asked_question and scope_conflict(case.question_scope, derived, quantity=case.profile.quantity):
        issues.append(
            _issue(SCOPE_MISMATCH, "a figure stated for the site is used for the monument alone", index)
        )
    return issues, derived


# --- D. question relevance ----------------------------------------------------------------------------------


def _relevance(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], case: _Case
) -> list[ValidationIssue]:
    """Necessary conditions for a quotation to answer the question: it holds the kind of answer asked for,
    and it (or its listing or heading) mentions what the question asks about. Passing them does not show
    that the quotation answers the question."""
    profile = case.profile
    quote = claim.quote or ""
    context = f"{claim.listing or ''} {quote}"
    stems = frozenset(content_stems(context))
    names_landmark = case.names.names_monument(quote) or (
        case.aliases is not None and case.aliases.names(quote, case.landmark.id)
    )
    headings = frozenset(
        stem for passage in passages if names_landmark for stem in content_stems(passage.section)
    )
    issues: list[ValidationIssue] = []
    missing_kind = _missing_kind(profile, quote)
    if missing_kind:
        issues.append(_issue(NOT_RESPONSIVE, f"the quotation states no {missing_kind}", index))
    entities = set(profile.entity_terms)
    plain = [term for term in profile.required_terms if term not in entities]
    # A statement shown because it contradicts another quoted value need not share the question's wording;
    # that it states a different value of the kind asked for is checked under factual support.
    contradicting = claim.disputed and bool(claim.contradicted_by)
    if (
        plain
        and not contradicting
        and not any(term_covered(term, stems) or term_covered(term, headings) for term in plain)
    ):
        issues.append(
            _issue(NOT_RESPONSIVE, "the quotation does not mention what the question asks about", index)
        )
    if any(not any(covers(cue, stems) for cue in group) for group in profile.cue_groups):
        issues.append(_issue(NOT_RESPONSIVE, "the quotation does not say what the question asks", index))
    return issues


def _missing_kind(profile: QuestionProfile, quote: str) -> str | None:
    """The kind of answer the question asks for when the quotation holds no expression of it."""
    checks: tuple[tuple[bool, bool, str], ...] = (
        (profile.intent is QuestionIntent.DIMENSION, has_measure(quote), "measure"),
        (profile.intent is QuestionIntent.PRICE, has_money(quote), "amount of money"),
        (profile.intent is QuestionIntent.OPENING_HOURS, has_clock_time(quote), "time of day"),
        (profile.intent is QuestionIntent.LOCATION, states_location(quote), "location"),
        (profile.intent is QuestionIntent.OPENING_STATUS, states_opening(quote), "statement of opening"),
        (profile.wants_agent, names_builder(quote), "doer"),
        (
            bool(profile.agent_terms),
            names_doer(quote, sorted(frozenset().union(*(synonyms(term) for term in profile.agent_terms))))
            if profile.agent_terms
            else True,
            "doer",
        ),
        (
            AnswerType.NUMBER in profile.answer_types and bool(profile.required_terms),
            has_number(quote) and number_near(quote, profile.counted_terms),
            "number of what the question counts",
        ),
    )
    for wanted, present, name in checks:
        if wanted:
            return None if present else name
    if profile.answer_types and not satisfied_types(quote, profile.answer_types):
        return "/".join(kind.value for kind in profile.answer_types)
    return None


# --- E. temporal support ------------------------------------------------------------------------------------


def _temporal(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], case: _Case
) -> tuple[list[ValidationIssue], bool]:
    """Visitor information carries the date its source gives and is not older than the limit; a question
    conditioned on a day, month or season is answered only by a statement of that condition. Returns the
    issues and whether the claim is time-bound at all."""
    issues: list[ValidationIssue] = []
    quote = claim.quote or ""
    stamps: list[str] = []
    retrieved: list[str] = []
    for passage in passages:
        for sentence in source_sentences(passage.text):
            quoted_here = quote and (collapse(quote) in sentence.text or sentence.text in collapse(quote))
            if quoted_here and sentence.updated is not None:
                stamps.append(sentence.updated.label)
                limit = case.settings.visitor_info_max_age_days
                if case.today is not None and sentence.updated.age_days(case.today) > limit:
                    issues.append(_issue(STALE, "the source's own date is older than the limit", index))
        info = case.sources.get(passage.doc_id)
        if info is not None and info.retrieved_date:
            retrieved.append(info.retrieved_date)
    issues.extend(_dating(claim, index, quote, stamps, retrieved, case.answer))
    conditioned = case.asked_question and case.profile.conditioned
    if conditioned and not supports_condition(f"{claim.listing or ''} {quote}", case.profile):
        issues.append(
            _issue(
                CONDITION_UNSUPPORTED,
                "the quotation does not state the day or period the question is conditioned on",
                index,
            )
        )
    return issues, claim.time_sensitive or is_visitor_statement(quote) or conditioned


def _dating(
    claim: AnswerClaim,
    index: int,
    quote: str,
    stamps: Sequence[str],
    retrieved: Sequence[str],
    answer: GroundedAnswer,
) -> list[ValidationIssue]:
    """Visitor information is never quoted as current fact: it carries the date its source gives (or says
    that the source gives none) and the answer carries the time-sensitivity notice."""
    issues: list[ValidationIssue] = []
    visitor = is_visitor_statement(quote)
    if visitor and not claim.time_sensitive:
        issues.append(_issue(UNDATED_VISITOR_INFO, "visitor information is quoted as a timeless fact", index))
    if claim.time_sensitive:
        outside = claim.text.replace(f'"{quote}"', " ")
        if claim.as_of is None:
            if "undated" not in outside:
                issues.append(_issue(UNDATED_VISITOR_INFO, "no date and no undated marker", index))
        elif claim.as_of not in outside or claim.as_of not in {*stamps, *retrieved}:
            issues.append(_issue(UNDATED_VISITOR_INFO, "the stated date is not the source's", index))
        if stamps and claim.as_of not in stamps:
            issues.append(
                _issue(UNDATED_VISITOR_INFO, "the source's update date is not the one stated", index)
            )
        if TIME_SENSITIVE not in answer.notice_codes:
            issues.append(_issue(UNDATED_VISITOR_INFO, "the time-sensitivity notice is missing", index))
    return issues


# --- F. factual support -------------------------------------------------------------------------------------


def _factual(
    claim: AnswerClaim, index: int, passages: Sequence[TextEvidence], case: _Case, undisclosed: bool
) -> tuple[list[ValidationIssue], FactualSupport]:
    """The level of support the retrieved evidence gives the statement. Recorded agreement and conflict are
    re-derived from the passages they name: an agreeing passage has to come from another publisher, belong
    to the landmark and state the same value or name; a contradicting one has to state a different value."""
    issues: list[ValidationIssue] = []
    quote = claim.quote or ""
    if undisclosed:
        issues.append(
            _issue(UNDISCLOSED_CONFLICT, "quoted statements disagree without a conflict notice", index)
        )
    if claim.disputed and CONFLICTING_SOURCES not in case.answer.notice_codes:
        issues.append(_issue(UNDISCLOSED_CONFLICT, "a disputed statement lacks the conflict notice", index))
    if claim.disputed != bool(claim.contradicted_by):
        issues.append(_issue(UNSUPPORTED_AGREEMENT, "the dispute is recorded without its evidence", index))
    publishers = {_publisher(passage, case.sources) for passage in passages}
    exclude = landmark_stems(case.landmark.id, case.aliases)
    own_values = answer_values(quote, case.profile)
    for evidence_id in claim.corroborated_by:
        other = case.text.get(evidence_id)
        agrees = (
            other is not None
            and other.landmark_id == case.landmark.id
            and not text_risks(other.text)
            and all(
                any(
                    independent(publisher, _publisher(other, case.sources), quote, sentence.text)
                    and statements_agree(quote, sentence.text, case.profile, exclude)
                    for sentence in source_sentences(other.text)
                )
                for publisher in publishers
            )
        )
        if not agrees or not publishers:
            issues.append(
                _issue(UNSUPPORTED_AGREEMENT, f"{evidence_id} does not independently state the same", index)
            )
    for evidence_id in claim.contradicted_by:
        other = case.text.get(evidence_id)
        differs = other is not None and any(
            values_disagree(own_values, answer_values(sentence.text, case.profile))
            for sentence in source_sentences(other.text)
        )
        if not differs:
            issues.append(
                _issue(UNSUPPORTED_AGREEMENT, f"{evidence_id} does not state a different value", index)
            )
    if claim.disputed:
        return issues, FactualSupport.DISPUTED
    if claim.corroborated_by:
        return issues, FactualSupport.CORROBORATED
    if not case.asked_question:
        return issues, FactualSupport.NOT_ASSESSED
    return issues, FactualSupport.SINGLE_SOURCE


def _publisher(passage: TextEvidence, sources: Mapping[str, SourceInfo]) -> str:
    info = sources.get(passage.doc_id)
    return info.publisher if info is not None else ""


def _undisclosed_conflicts(answer: GroundedAnswer, profile: QuestionProfile) -> frozenset[int]:
    """Indices of quoted statements that give disagreeing values of the kind the question asks for while
    the answer neither marks them as disputed nor carries the conflict notice."""
    stated = [
        (index, answer_values(claim.quote or "", profile))
        for index, claim in enumerate(answer.claims)
        if claim.kind is ClaimKind.SOURCE_STATEMENT
    ]
    flagged: set[int] = set()
    for position, (left_index, left) in enumerate(stated):
        for right_index, right in stated[position + 1 :]:
            if not values_disagree(left, right):
                continue
            disclosed = (
                CONFLICTING_SOURCES in answer.notice_codes
                and answer.claims[left_index].disputed
                and answer.claims[right_index].disputed
            )
            if not disclosed:
                flagged.update((left_index, right_index))
    return frozenset(flagged)


def _issue(code: str, message: str, index: int | None = None) -> ValidationIssue:
    return ValidationIssue(code, message, location=None if index is None else f"sentence {index}")
