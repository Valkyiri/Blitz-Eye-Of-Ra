"""Grounded answers (FR-6, FR-7, AC-8, AC-9): deterministic template composition and citation verification.

Every factual sentence carries at least one citation label that resolves to an evidence id in the pack.
The template quotes corpus text verbatim (CC BY-SA attribution travels with the evidence) and never invents
a claim.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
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


@dataclass(frozen=True, slots=True)
class Citation:
    label: str
    evidence_id: str
    sentence_index: int


@dataclass(frozen=True, slots=True)
class GroundedAnswer:
    sentences: tuple[str, ...]
    citations: tuple[Citation, ...]
    abstained: bool
    abstain_reason: str | None = None
    lang: str = _DEFAULT_LANG

    @property
    def text(self) -> str:
        return " ".join(self.sentences)

    @property
    def labels(self) -> dict[str, str]:
        return {citation.label: citation.evidence_id for citation in self.citations}


ABSTAIN_MESSAGES: Final = {
    UnknownReason.LOW_SIMILARITY: "No landmark in the slice set matched this image closely enough.",
    UnknownReason.LOW_MARGIN: "The image resembles more than one landmark too closely to decide.",
    UnknownReason.NO_GALLERY: "No reference gallery is available.",
    UnknownReason.INPUT_REJECTED: "The image could not be processed.",
}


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
    The second sentence states the calibrated confidence and how many photographs by how many
    photographers support the match, so a close gallery match never reads as certainty (Milestone 7).
    """
    if isinstance(pack.decision, Unknown):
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
    sentences.append(
        f"The calibrated recognition confidence is {decision.confidence:.2f} (a rescaled score, not a "
        f"probability); {len(supporting)} reference photograph{'s' if len(supporting) != 1 else ''} by "
        f"{photographers} support the match {marks}."
    )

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
