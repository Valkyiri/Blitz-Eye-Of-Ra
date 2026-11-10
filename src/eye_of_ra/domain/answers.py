"""Grounded answers (FR-6, FR-7, AC-8, AC-9): the answer value, the Milestone 4 template composer and the
citation verifier.

Every factual sentence carries at least one citation label that resolves to an evidence id in the pack.
An answer is a sequence of typed claims (one per sentence: the identification, the recognition confidence,
or a statement quoted from a text source) plus typed notices, which are fixed-wording remarks about the
evidence (weak match, dated visitor information, sources disagree, question not answered) and never carry
facts of their own. ``compose_answer`` is the Milestone 4 to 7 template (answer policy ``template``); the
evidence-constrained generator of Milestone 8 lives in ``answer_generation.py``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.errors import DomainError, ValidationIssue
from eye_of_ra.domain.evidence import EvidencePack, TextEvidence
from eye_of_ra.domain.fusion import quotable
from eye_of_ra.domain.queries import PARTIAL_SUPPORT
from eye_of_ra.domain.recognition import Identified, Unknown, UnknownReason
from eye_of_ra.domain.taxonomy import LandmarkRegistry

_CITATION_LABEL = re.compile(r"\[(V\d+|T\d+)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_MAX_QUOTE_CHARS: Final = 320
_DEFAULT_LANG: Final = "en"


class AnswerPolicy(StrEnum):
    """How the answer is produced: ``template`` is the Milestone 4 to 7 composer (lead sentences of the
    retrieved passages), ``grounded`` the evidence-constrained generator with claim verification."""

    TEMPLATE = "template"
    GROUNDED = "grounded"


class AnswerStatus(StrEnum):
    """What the answer amounts to. ``unanswered`` keeps the identification but answers no question;
    ``qualified`` answers with at least one caveat notice; ``abstained`` identifies nothing."""

    ANSWERED = "answered"
    QUALIFIED = "qualified"
    UNANSWERED = "unanswered"
    ABSTAINED = "abstained"


class ClaimKind(StrEnum):
    IDENTIFICATION = "identification"
    """The photograph was matched to a landmark; supported by the decision and visual evidence only."""
    CONFIDENCE = "recognition_confidence"
    SOURCE_STATEMENT = "source_statement"
    """A text source states the quoted words; supported by the cited passage containing them verbatim."""


@dataclass(frozen=True, slots=True)
class Citation:
    label: str
    evidence_id: str
    sentence_index: int


@dataclass(frozen=True, slots=True)
class AnswerClaim:
    """One emitted sentence as a typed claim. ``quote`` is the verbatim source text of a source statement,
    ``listing`` the guide entry it belongs to, ``as_of`` the date a time-sensitive statement is tied to."""

    kind: ClaimKind
    text: str
    subject_landmark_id: str
    labels: tuple[str, ...]
    quote: str | None = None
    listing: str | None = None
    time_sensitive: bool = False
    as_of: str | None = None
    disputed: bool = False
    scope: str | None = None
    """What a source statement is about: ``monument`` (the identified landmark itself) or ``site`` (its
    site, a complex or several monuments together). ``None`` for identification and confidence claims."""
    source_doc_ids: tuple[str, ...] = ()
    """Documents (``kind:locator@revision``) the statement is quoted from."""
    source_class: str | None = None
    """How the source is made (``encyclopedic``, ``travel_guide``, ``structured_data``, ``unknown``); a
    description, not a trust level."""
    corroborated_by: tuple[str, ...] = ()
    """Evidence ids of retrieved passages from other publishers that state the same value or name."""
    contradicted_by: tuple[str, ...] = ()
    """Evidence ids of retrieved passages that state a different value."""


@dataclass(frozen=True, slots=True)
class AnswerNotice:
    """A fixed-wording remark about the evidence. ``lead`` notices are read before the quoted statements."""

    code: str
    text: str
    lead: bool = False


@dataclass(frozen=True, slots=True)
class GroundedAnswer:
    sentences: tuple[str, ...]
    citations: tuple[Citation, ...]
    abstained: bool
    abstain_reason: str | None = None
    lang: str = _DEFAULT_LANG
    status: AnswerStatus = AnswerStatus.ANSWERED
    claims: tuple[AnswerClaim, ...] = ()
    notices: tuple[AnswerNotice, ...] = ()
    question_intent: str | None = None

    def __post_init__(self) -> None:
        if self.abstained and self.status is not AnswerStatus.ABSTAINED:
            object.__setattr__(self, "status", AnswerStatus.ABSTAINED)
        if self.claims and len(self.claims) != len(self.sentences):
            raise DomainError("an answer with typed claims needs one claim per sentence")

    @property
    def text(self) -> str:
        """The cited sentences joined: every sentence in it carries a citation label. This is the meaning
        the field has had since Milestone 4; notices are not part of it (see ``full_text``)."""
        return " ".join(self.sentences)

    @property
    def full_text(self) -> str:
        """Sentences and notices in reading order: identification and confidence, lead notices, the quoted
        statements, closing notices. Notices are uncited remarks about the evidence, so this text is for
        display and is not what the citation rules (AC-8, AC-9) are stated over."""
        if not self.notices:
            return " ".join(self.sentences)
        head = [
            sentence
            for sentence, claim in zip(self.sentences, self.claims, strict=False)
            if claim.kind is not ClaimKind.SOURCE_STATEMENT
        ]
        if not self.claims:
            head = list(self.sentences)
        body = list(self.sentences[len(head) :])
        lead = [notice.text for notice in self.notices if notice.lead]
        tail = [notice.text for notice in self.notices if not notice.lead]
        return " ".join([*head, *lead, *body, *tail])

    @property
    def labels(self) -> dict[str, str]:
        return {citation.label: citation.evidence_id for citation in self.citations}

    @property
    def notice_codes(self) -> frozenset[str]:
        return frozenset(notice.code for notice in self.notices)

    def source_claims(self) -> tuple[AnswerClaim, ...]:
        return tuple(claim for claim in self.claims if claim.kind is ClaimKind.SOURCE_STATEMENT)


ABSTAIN_MESSAGES: Final = {
    UnknownReason.LOW_SIMILARITY: "No landmark in the slice set matched this image closely enough.",
    UnknownReason.LOW_MARGIN: "The image resembles more than one landmark too closely to decide.",
    UnknownReason.NO_GALLERY: "No reference gallery is available.",
    UnknownReason.INPUT_REJECTED: "The image could not be processed.",
}


def match_score_sentence(score: float, photographs: int, photographers: str, marks: str) -> str:
    """The second sentence of an identified answer: the match score and the photographs that support it.

    The number is the decision's rescaled score (0 at the acceptance threshold, 1 at the top of the
    recognizer's scale). It is not a probability and it is not calibrated: on the frozen test split its
    reliability error was 0.41 (Milestone 9), so the sentence calls it a score and says what it is not."""
    return (
        f"The match score is {score:.2f} on a scale from 0 at the acceptance threshold to 1 at the top (a "
        f"rescaled score of the recognizer, not a probability that the identification is right); "
        f"{photographs} reference photograph{'s' if photographs != 1 else ''} by {photographers} support the "
        f"match {marks}."
    )


def compose_answer(
    pack: EvidencePack,
    registry: LandmarkRegistry,
    question: str | None = None,
    max_passages: int = 3,
    min_support: float = PARTIAL_SUPPORT,
    asked_landmarks: Sequence[str] = (),
) -> GroundedAnswer:
    """Build an answer from the pack alone; abstain on ``Unknown`` or when no reference image supports it.

    With a question, only passages whose ``support`` reaches ``min_support`` are quoted: a passage that was
    merely returned by search does not count as evidence for the question (Milestone 6 brief §5). A passage
    that names another registry landmark is quoted only if the question asked about it (``asked_landmarks``).
    The second sentence states the rescaled match score and how many photographs by how many
    photographers support the match, so a close gallery match never reads as certainty (Milestone 7).
    """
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

    sentences: list[str] = []
    citations: list[Citation] = []
    visual_labels = [f"V{index}" for index in range(1, len(supporting) + 1)]
    for label, item in zip(visual_labels, supporting, strict=True):
        citations.append(Citation(label, item.image_id, 0))
    site = registry.site(landmark.site_id)
    region = registry.region(landmark.region_id)
    where = f" at {site.name_en}" if site else ""
    where += f", {region.name_en}" if region else ""
    marks = "".join(f"[{label}]" for label in visual_labels)
    sentences.append(f"This photograph shows the {landmark.name_en} ({landmark.name_ar}){where} {marks}.")
    groups = {item.source_group_id for item in supporting if item.source_group_id}
    photographers = (
        f"{len(groups)} photographer{'s' if len(groups) != 1 else ''}"
        if groups
        else "unrecorded photographers"
    )
    sentences.append(match_score_sentence(decision.confidence, len(supporting), photographers, marks))

    passages = [
        item
        for item in pack.text
        if item.landmark_id == landmark.id
        and (question is None or item.support is None or item.support >= min_support)
        and quotable(item, asked_landmarks)
    ][:max_passages]
    for offset, passage in enumerate(passages, start=1):
        quote = _lead_sentences(passage)
        if not quote:
            continue
        label = f"T{offset}"
        index = len(sentences)
        sentences.append(f"{quote} [{label}]")
        citations.append(Citation(label, passage.chunk_id, index))
    # With a question and no supporting passage, the answer stays identification-only: the pack's coverage
    # flags (no_passage_for_question, low_support) say why, and nothing uncited is added here.
    return GroundedAnswer(tuple(sentences), tuple(citations), abstained=False)


def unknown_answer(pack: EvidencePack, registry: LandmarkRegistry) -> GroundedAnswer:
    """The abstention for an ``Unknown`` decision: no sentence, no citation, a reason, and for an abstention
    between monuments of one site the site and its candidates (never a monument)."""
    if not isinstance(pack.decision, Unknown):
        raise DomainError("unknown_answer needs an Unknown decision")
    reason = ABSTAIN_MESSAGES[pack.decision.reason]
    if pack.site_hint is not None:
        site = registry.site(pack.site_hint.site_id)
        names = [registry.landmark(c.landmark_id) for c in pack.site_hint.candidates]
        listed = ", ".join(landmark.name_en for landmark in names if landmark is not None)
        where = site.name_en if site is not None else pack.site_hint.site_id
        reason = (
            f"{reason} The closest reference photographs are all at {where} ({listed}); the specific "
            "monument could not be determined, so only the site is suggested."
        )
    return GroundedAnswer((), (), abstained=True, abstain_reason=reason)


def _lead_sentences(passage: TextEvidence) -> str:
    text = " ".join(passage.text.split())
    parts = _SENTENCE_END.split(text)
    quote = ""
    for part in parts:
        candidate = f"{quote} {part}".strip()
        if len(candidate) > _MAX_QUOTE_CHARS and quote:
            break
        quote = candidate
        if len(quote) >= _MAX_QUOTE_CHARS // 2:
            break
    return quote[:_MAX_QUOTE_CHARS].rstrip()


def verify_citations(answer: GroundedAnswer, pack: EvidencePack) -> list[ValidationIssue]:
    """AC-8 citation presence and AC-9 citation validity for a composed answer."""
    issues: list[ValidationIssue] = []
    if answer.abstained:
        return issues
    labels = answer.labels
    for index, sentence in enumerate(answer.sentences):
        found = _CITATION_LABEL.findall(sentence)
        if not found:
            issues.append(
                ValidationIssue(
                    "ANS-UNCITED", "factual sentence without citation", location=f"sentence {index}"
                )
            )
        for label in found:
            evidence_id = labels.get(label)
            if evidence_id is None or evidence_id not in pack.evidence_ids:
                issues.append(
                    ValidationIssue(
                        "ANS-INVALID-CITATION",
                        f"label {label} does not resolve to pack evidence",
                        location=f"sentence {index}",
                    )
                )
    return issues
