"""Use case: the end-to-end slice pipeline (ARCHITECTURE.md §3 steps 2-7).

image -> encode -> nearest-neighbour recognition with abstention -> visual evidence -> text evidence -> typed
evidence pack -> deterministic grounded answer -> citation verification.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answers import GroundedAnswer, compose_answer, verify_citations
from eye_of_ra.domain.claims import Conflict, conflicts_among
from eye_of_ra.domain.corpus import SourceScope
from eye_of_ra.domain.errors import ValidationIssue
from eye_of_ra.domain.evidence import EvidencePack, ImageEvidence, TextEvidence
from eye_of_ra.domain.images import DecodedImage
from eye_of_ra.domain.ports import GalleryIndex, ImageEncoder, Recognizer, TextRetriever
from eye_of_ra.domain.queries import MAX_QUESTION_CHARS, PARTIAL_SUPPORT, sanitize_question, support_score
from eye_of_ra.domain.recognition import AbstentionPolicy, GalleryHit, Identified, RecognitionDecision
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.scoring import RecognitionPolicy
from eye_of_ra.domain.taxonomy import LandmarkRegistry

NO_PASSAGE_FOR_QUESTION = "no_passage_for_question"
NO_TEXT_EVIDENCE = "no_text_evidence"
ABSTAINED = "abstained"
LOW_SUPPORT = "low_support"
"""Passages were returned but none contains enough of the question's terms to count as support."""
QUESTION_NAMES_OTHER_LANDMARK = "question_names_other_landmark"
"""The question names a landmark other than the identified one; evidence stays with the identified one."""
CONFLICTING_EVIDENCE = "conflicting_evidence"
"""Two returned passages disagree on a measurement or construction date (domain.claims)."""
WIDER_SCOPE_EVIDENCE = "wider_scope_evidence"
"""A returned passage comes from a site- or mention-scoped document and may concern a related monument."""


@dataclass(frozen=True, slots=True)
class GalleryProvenance:
    image_id: str
    landmark_id: str
    view_type: ViewType
    source_url: str
    license: str
    attribution_text: str | None


@dataclass(frozen=True, slots=True)
class PipelineResult:
    decision: RecognitionDecision
    hits: tuple[GalleryHit, ...]
    pack: EvidencePack
    answer: GroundedAnswer
    verification: tuple[ValidationIssue, ...]


class SlicePipeline:
    def __init__(
        self,
        registry: LandmarkRegistry,
        encoder: ImageEncoder,
        index: GalleryIndex,
        retriever: TextRetriever,
        policy: AbstentionPolicy | RecognitionPolicy,
        provenance: Mapping[str, GalleryProvenance],
        *,
        recognizer: Recognizer | None = None,
        policy_metadata: Mapping[str, Any] | None = None,
        search_k: int = 20,
        visual_k: int = 5,
        text_k: int = 3,
        aliases: AliasTable | None = None,
        conflicts: Sequence[Conflict] = (),
        max_question_chars: int = MAX_QUESTION_CHARS,
    ) -> None:
        if isinstance(policy, RecognitionPolicy) and recognizer is None:
            raise ValueError("a RecognitionPolicy needs a fitted recognizer")
        self._registry = registry
        self._encoder = encoder
        self._index = index
        self._retriever = retriever
        self._policy = policy
        self._recognizer = recognizer
        self._policy_metadata = dict(policy_metadata or {})
        self._provenance = provenance
        self._sites = {landmark.id: landmark.site_id for landmark in registry.landmarks}
        self._search_k = search_k
        self._visual_k = visual_k
        self._text_k = text_k
        self._aliases = aliases
        self._conflicts = tuple(conflicts)
        self._max_question_chars = max_question_chars

    @property
    def model_id(self) -> str:
        return self._encoder.model_id

    @property
    def gallery_size(self) -> int:
        return self._index.size

    @property
    def policy_metadata(self) -> dict[str, Any]:
        """Recognizer, rule, thresholds, dataset and calibration identifiers exposed by ``/v1/version``."""
        if isinstance(self._policy, RecognitionPolicy):
            base: dict[str, Any] = {
                "recognizer": self._recognizer.name if self._recognizer else None,
                "rule": self._policy.rule.value,
                "threshold": self._policy.threshold,
                "min_margin": self._policy.min_margin,
            }
        else:
            base = {
                "recognizer": "nearest_neighbour",
                "rule": "similarity_and_margin",
                "threshold": self._policy.min_similarity,
                "min_margin": self._policy.min_margin,
            }
        return {**base, **self._policy_metadata}

    def identify(self, image: DecodedImage) -> tuple[RecognitionDecision, tuple[GalleryHit, ...]]:
        vector = self._encoder.encode([image])[0]
        hits = tuple(self._index.search(vector, self._search_k))
        if isinstance(self._policy, RecognitionPolicy) and self._recognizer is not None:
            return self._policy.decide(self._recognizer.scores(vector), self._sites), hits
        if isinstance(self._policy, AbstentionPolicy):
            return self._policy.decide(hits, self._sites), hits
        raise ValueError("unsupported policy configuration")  # pragma: no cover - guarded in __init__

    def answer(self, image: DecodedImage, question: str | None = None) -> PipelineResult:
        """Identify, retrieve and compose. The question is untrusted input: it is normalised and bounded first
        (``DomainError`` when too long) and only ever used as a search query, never as an instruction."""
        question = sanitize_question(question, self._max_question_chars)
        decision, hits = self.identify(image)
        pack = self._fuse(decision, hits, question)
        answer = compose_answer(pack, self._registry, question)
        issues = verify_citations(answer, pack)
        if issues:
            answer = GroundedAnswer((), (), abstained=True, abstain_reason="Citation verification failed.")
        return PipelineResult(decision, hits, pack, answer, tuple(issues))

    def _fuse(
        self, decision: RecognitionDecision, hits: tuple[GalleryHit, ...], question: str | None
    ) -> EvidencePack:
        if not isinstance(decision, Identified):
            return EvidencePack(decision, (), (), frozenset({ABSTAINED}))
        landmark_id = decision.top.landmark_id
        visual = tuple(
            self._evidence_for(hit)
            for hit in hits
            if hit.landmark_id == landmark_id and hit.image_id in self._provenance
        )[: self._visual_k]
        flags: set[str] = set()
        text: tuple[TextEvidence, ...]
        if question:
            found = self._retriever.search(question, [landmark_id], self._text_k)
            text = tuple(dataclasses.replace(hit, support=support_score(question, hit.text)) for hit in found)
            if not text:
                flags.add(NO_PASSAGE_FOR_QUESTION)
            elif max(item.support or 0.0 for item in text) < PARTIAL_SUPPORT:
                flags.add(LOW_SUPPORT)
            if self._aliases is not None and self._aliases.detect(question) - {landmark_id}:
                flags.add(QUESTION_NAMES_OTHER_LANDMARK)
        else:
            text = tuple(self._retriever.overview(landmark_id, self._text_k))
        if not text:
            flags.add(NO_TEXT_EVIDENCE)
        if any(item.scope != SourceScope.LANDMARK.value for item in text):
            flags.add(WIDER_SCOPE_EVIDENCE)
        if self._conflicts and conflicts_among(self._conflicts, [item.chunk_id for item in text]):
            flags.add(CONFLICTING_EVIDENCE)
        return EvidencePack(decision, visual, text, frozenset(flags))

    def _evidence_for(self, hit: GalleryHit) -> ImageEvidence:
        provenance = self._provenance[hit.image_id]
        return ImageEvidence(
            image_id=hit.image_id,
            landmark_id=hit.landmark_id,
            similarity=max(-1.0, min(1.0, hit.similarity)),
            view_type=provenance.view_type,
            source_url=provenance.source_url,
            license=provenance.license,
            attribution_text=provenance.attribution_text,
        )
