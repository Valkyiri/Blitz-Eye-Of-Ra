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
from eye_of_ra.domain.evidence import EvidencePack, TextEvidence
from eye_of_ra.domain.fusion import (
    LOW_CONFIDENCE,
    PASSAGE_NAMES_OTHER_LANDMARK,
    SITE_LEVEL_HINT,
    annotate_related_landmarks,
    confidence_flags,
    quotable,
    site_hint_for,
)
from eye_of_ra.domain.images import DecodedImage
from eye_of_ra.domain.ports import GalleryIndex, ImageEncoder, Recognizer, TextRetriever
from eye_of_ra.domain.queries import MAX_QUESTION_CHARS, PARTIAL_SUPPORT, sanitize_question, support_score
from eye_of_ra.domain.recognition import AbstentionPolicy, GalleryHit, Identified, RecognitionDecision
from eye_of_ra.domain.scoring import RecognitionPolicy
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.visual_evidence import (
    DEFAULT_MAX_PER_GROUP,
    NEAR_DUPLICATE_SIMILARITY,
    FusionPolicy,
    GalleryProvenance,
    select_visual_evidence,
)

__all__ = ["GalleryProvenance", "PipelineResult", "SlicePipeline"]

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
        fusion_policy: FusionPolicy = FusionPolicy.DIVERSE,
        excluded_gallery: Mapping[str, str] | None = None,
        max_per_group: int = DEFAULT_MAX_PER_GROUP,
        near_duplicate_similarity: float = NEAR_DUPLICATE_SIMILARITY,
        low_confidence: float = LOW_CONFIDENCE,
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
        self._fusion_policy = fusion_policy
        self._excluded_gallery = dict(excluded_gallery or {})
        self._max_per_group = max_per_group
        self._near_duplicate_similarity = near_duplicate_similarity
        self._low_confidence = low_confidence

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
        return {**base, "fusion_policy": self._fusion_policy.value, **self._policy_metadata}

    @property
    def fusion_policy(self) -> FusionPolicy:
        return self._fusion_policy

    @property
    def min_margin(self) -> float:
        return self._policy.min_margin

    def identify(self, image: DecodedImage) -> tuple[RecognitionDecision, tuple[GalleryHit, ...]]:
        return self.identify_vector(self._encoder.encode([image])[0])

    def identify_vector(self, vector: Sequence[float]) -> tuple[RecognitionDecision, tuple[GalleryHit, ...]]:
        """Recognition from an embedding produced by the configured encoder (evaluation reuses cached
        vectors)."""
        hits = tuple(self._index.search(vector, self._search_k))
        if isinstance(self._policy, RecognitionPolicy) and self._recognizer is not None:
            return self._policy.decide(self._recognizer.scores(vector), self._sites), hits
        if isinstance(self._policy, AbstentionPolicy):
            return self._policy.decide(hits, self._sites), hits
        raise ValueError("unsupported policy configuration")  # pragma: no cover - guarded in __init__

    def answer(self, image: DecodedImage, question: str | None = None) -> PipelineResult:
        """Identify, retrieve and compose. The question is untrusted input: it is normalised and bounded first
        (``DomainError`` when too long) and only ever used as a search query, never as an instruction."""
        return self.answer_embedding(self._encoder.encode([image])[0], question)

    def answer_embedding(self, vector: Sequence[float], question: str | None = None) -> PipelineResult:
        """``answer`` from an embedding of the query image (same encoder); evaluation uses cached vectors."""
        question = sanitize_question(question, self._max_question_chars)
        decision, hits = self.identify_vector(vector)
        asked = self._asked_landmarks(question)
        pack = self._fuse(decision, hits, question, asked)
        answer = compose_answer(pack, self._registry, question, asked_landmarks=asked)
        issues = verify_citations(answer, pack)
        if issues:
            answer = GroundedAnswer((), (), abstained=True, abstain_reason="Citation verification failed.")
        return PipelineResult(decision, hits, pack, answer, tuple(issues))

    def _asked_landmarks(self, question: str | None) -> tuple[str, ...]:
        if not question or self._aliases is None:
            return ()
        return tuple(sorted(self._aliases.detect(question)))

    def _fuse(
        self,
        decision: RecognitionDecision,
        hits: tuple[GalleryHit, ...],
        question: str | None,
        asked: tuple[str, ...] = (),
    ) -> EvidencePack:
        diverse = self._fusion_policy is FusionPolicy.DIVERSE
        if not isinstance(decision, Identified):
            hint = site_hint_for(decision, self.min_margin) if diverse else None
            abstain_flags = {ABSTAINED} | ({SITE_LEVEL_HINT} if hint is not None else set())
            return EvidencePack(decision, (), (), frozenset(abstain_flags), site_hint=hint)
        landmark_id = decision.top.landmark_id
        selection = select_visual_evidence(
            hits,
            landmark_id,
            self._provenance,
            self._visual_k,
            policy=self._fusion_policy,
            vectors=self._candidate_vectors(hits, landmark_id) if diverse else None,
            excluded_ids=self._excluded_gallery,
            max_per_group=self._max_per_group,
            near_duplicate_similarity=self._near_duplicate_similarity,
        )
        flags: set[str] = set(selection.flags)
        text: tuple[TextEvidence, ...]
        if question:
            found = self._retriever.search(question, [landmark_id], self._text_k)
            text = tuple(dataclasses.replace(hit, support=support_score(question, hit.text)) for hit in found)
            if not text:
                flags.add(NO_PASSAGE_FOR_QUESTION)
            elif max(item.support or 0.0 for item in text) < PARTIAL_SUPPORT:
                flags.add(LOW_SUPPORT)
            if set(asked) - {landmark_id}:
                flags.add(QUESTION_NAMES_OTHER_LANDMARK)
        else:
            text = tuple(self._retriever.overview(landmark_id, self._text_k))
        if not text:
            flags.add(NO_TEXT_EVIDENCE)
        if diverse:
            text = annotate_related_landmarks(text, landmark_id, self._aliases)
            if any(not quotable(item, asked) for item in text):
                flags.add(PASSAGE_NAMES_OTHER_LANDMARK)
            flags |= confidence_flags(decision, self._low_confidence)
        if any(item.scope != SourceScope.LANDMARK.value for item in text):
            flags.add(WIDER_SCOPE_EVIDENCE)
        if self._conflicts and conflicts_among(self._conflicts, [item.chunk_id for item in text]):
            flags.add(CONFLICTING_EVIDENCE)
        return EvidencePack(decision, selection.evidence, text, frozenset(flags))

    def _candidate_vectors(
        self, hits: tuple[GalleryHit, ...], landmark_id: str
    ) -> dict[str, tuple[float, ...]]:
        vectors: dict[str, tuple[float, ...]] = {}
        for hit in hits:
            if hit.landmark_id == landmark_id:
                vector = self._index.vector_of(hit.image_id)
                if vector is not None:
                    vectors[hit.image_id] = vector
        return vectors
