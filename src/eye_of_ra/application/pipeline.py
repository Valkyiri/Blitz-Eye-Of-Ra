"""Use case: the end-to-end slice pipeline (ARCHITECTURE.md §3 steps 2-7).

image -> encode -> nearest-neighbour recognition with abstention -> visual evidence -> text evidence -> typed
evidence pack -> deterministic grounded answer -> citation verification.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answer_generation import (
    CORE_FACT_INTENTS,
    VISITOR_FACT_INTENTS,
    AnswerConfig,
    generate_answer,
)
from eye_of_ra.domain.answers import AnswerPolicy, GroundedAnswer, compose_answer, verify_citations
from eye_of_ra.domain.catalogue import CatalogueEntry, CatalogueSource, build_catalogue
from eye_of_ra.domain.claims import Conflict, conflicts_among
from eye_of_ra.domain.corpus import CorpusChunk, SourceScope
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
from eye_of_ra.domain.grounding import ClaimVerdict, VerificationReport, enforce, verify_claims
from eye_of_ra.domain.images import DecodedImage
from eye_of_ra.domain.locations import LandmarkLocation, StatementSource, find_location
from eye_of_ra.domain.ports import GalleryIndex, ImageEncoder, Recognizer, TextRetriever
from eye_of_ra.domain.queries import MAX_QUESTION_CHARS, PARTIAL_SUPPORT, sanitize_question, support_score
from eye_of_ra.domain.question_analysis import analyse_question
from eye_of_ra.domain.recognition import AbstentionPolicy, GalleryHit, Identified, RecognitionDecision
from eye_of_ra.domain.scoring import RecognitionPolicy
from eye_of_ra.domain.source_statements import SourceInfo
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
INTENT_EVIDENCE_ADDED = "intent_evidence_added"
DEFAULT_VISUAL_K = 5
CITATION_CHECK_FAILED = "Citation verification failed."
"""Abstention reason of an answer the pipeline withdrew because its citations did not verify."""
GENERATION_ERROR = "ANS-GENERATION-ERROR"
"""Issue code of an answer that failed closed on an internal error while it was generated."""
"""Supporting photographs returned with an identification."""
"""A returned passage comes from a site- or mention-scoped document and may concern a related monument."""


@dataclass(frozen=True, slots=True)
class PipelineResult:
    decision: RecognitionDecision
    hits: tuple[GalleryHit, ...]
    pack: EvidencePack
    answer: GroundedAnswer
    verification: tuple[ValidationIssue, ...]
    claim_verification: VerificationReport | None = None
    """Per-claim verdicts of the grounded answer before rejected claims were removed."""

    @property
    def claim_verdicts(self) -> tuple[ClaimVerdict, ...]:
        """The verdicts of the claims of the answer as sent, aligned with ``answer.claims`` (empty for the
        template policy and for an abstention)."""
        if self.claim_verification is None or self.answer.abstained:
            return ()
        kept = self.claim_verification.kept()
        return kept if len(kept) == len(self.answer.claims) else ()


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
        visual_k: int = DEFAULT_VISUAL_K,
        text_k: int = 3,
        aliases: AliasTable | None = None,
        conflicts: Sequence[Conflict] = (),
        max_question_chars: int = MAX_QUESTION_CHARS,
        fusion_policy: FusionPolicy = FusionPolicy.DIVERSE,
        excluded_gallery: Mapping[str, str] | None = None,
        max_per_group: int = DEFAULT_MAX_PER_GROUP,
        near_duplicate_similarity: float = NEAR_DUPLICATE_SIMILARITY,
        low_confidence: float = LOW_CONFIDENCE,
        answer_policy: AnswerPolicy = AnswerPolicy.GROUNDED,
        sources: Mapping[str, SourceInfo] | None = None,
        answer_config: AnswerConfig | None = None,
        clock: Callable[[], date] = date.today,
        listing_chunks: Mapping[str, Sequence[CorpusChunk]] | None = None,
        fact_chunks: Mapping[str, Sequence[CorpusChunk]] | None = None,
        widen_evidence: bool = True,
        conflict_chunks: Mapping[str, CorpusChunk] | None = None,
        source_documents: Sequence[CatalogueSource] = (),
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
        self._answer_policy = answer_policy
        self._sources = dict(sources or {})
        self._answer_config = answer_config or AnswerConfig(low_confidence=low_confidence)
        self._clock = clock
        self._listing_chunks = {key: tuple(value) for key, value in (listing_chunks or {}).items()}
        self._fact_chunks = {key: tuple(value) for key, value in (fact_chunks or {}).items()}
        self._widen_evidence = widen_evidence
        self._conflict_chunks = dict(conflict_chunks or {})
        self._source_documents = tuple(source_documents)
        self._catalogue: tuple[CatalogueEntry, ...] | None = None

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
        return {
            **base,
            "fusion_policy": self._fusion_policy.value,
            "answer_policy": self._answer_policy.value,
            **self._policy_metadata,
        }

    @property
    def fusion_policy(self) -> FusionPolicy:
        return self._fusion_policy

    @property
    def answer_policy(self) -> AnswerPolicy:
        return self._answer_policy

    @property
    def aliases(self) -> AliasTable | None:
        return self._aliases

    @property
    def sources(self) -> Mapping[str, SourceInfo]:
        """The pinned source catalogue: only its documents may be quoted by the grounded policy."""
        return self._sources

    @property
    def registry(self) -> LandmarkRegistry:
        return self._registry

    @property
    def min_margin(self) -> float:
        return self._policy.min_margin

    @property
    def catalogue(self) -> tuple[CatalogueEntry, ...]:
        """The identities this pipeline can recognise: those with reference photographs in its gallery
        index, described from the registry, with the text sources of its corpus. Never the whole
        registry."""
        if self._catalogue is None:
            self._catalogue = build_catalogue(
                self._registry, self._index.landmark_ids, self._source_documents, self._locations()
            )
        return self._catalogue

    def _locations(self) -> dict[str, LandmarkLocation]:
        """Each landmark's position as the coordinate statement of its own cited documents records it
        (tourism product T4): read from the corpus, never geocoded or typed in."""
        found: dict[str, LandmarkLocation] = {}
        for landmark_id, chunks in self._fact_chunks.items():
            documents = {
                source.doc_id: StatementSource(
                    doc_id=source.doc_id,
                    title=source.title,
                    publisher=source.publisher,
                    url=source.url,
                    license=source.license,
                    scope=source.scope,
                    retrieved_at=source.retrieved_at,
                )
                for source in self._source_documents
                if source.landmark_id == landmark_id
            }
            location = find_location([(chunk.doc_id, chunk.text) for chunk in chunks], documents)
            if location is not None:
                found[landmark_id] = location
        return found

    def evidence_provenance(self, image_id: str) -> GalleryProvenance | None:
        """The validated provenance of a gallery photograph that may be shown as evidence, or ``None``
        for any other id (an image outside the gallery, or one excluded for its license or missing
        attribution)."""
        return self._provenance.get(image_id)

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
        answer, report = self._answer_for(pack, question, asked)
        issues = list(verify_citations(answer, pack))
        if issues:
            answer = GroundedAnswer((), (), abstained=True, abstain_reason=CITATION_CHECK_FAILED)
        if report is not None:
            issues.extend(report.issues)
        return PipelineResult(decision, hits, pack, answer, tuple(issues), report)

    def answer_pack(
        self, pack: EvidencePack, question: str | None = None
    ) -> tuple[GroundedAnswer, VerificationReport | None]:
        """The answer this pipeline's policy gives for a given evidence pack, with the claim verification
        report of the grounded policy. Evaluation uses it to answer from packs it has altered."""
        question = sanitize_question(question, self._max_question_chars)
        return self._answer_for(pack, question, self._asked_landmarks(question))

    def _answer_for(
        self, pack: EvidencePack, question: str | None, asked: tuple[str, ...]
    ) -> tuple[GroundedAnswer, VerificationReport | None]:
        if self._answer_policy is AnswerPolicy.TEMPLATE:
            return compose_answer(pack, self._registry, question, asked_landmarks=asked), None
        return self._grounded_answer(pack, question, asked)

    def _grounded_answer(
        self, pack: EvidencePack, question: str | None, asked: tuple[str, ...]
    ) -> tuple[GroundedAnswer, VerificationReport]:
        """Generate, verify every claim and remove what fails. Any error while doing so yields an abstention:
        a defect must never surface as a confident answer."""
        try:
            today = self._clock()
            draft = generate_answer(
                pack,
                self._registry,
                question,
                aliases=self._aliases,
                sources=self._sources,
                today=today,
                config=self._answer_config,
            )
            report = verify_claims(
                draft,
                pack,
                self._registry,
                question=question,
                aliases=self._aliases,
                asked_landmarks=asked,
                sources=self._sources,
                today=today,
                config=self._answer_config,
            )
            return enforce(draft, report), report
        except Exception as exc:  # fail closed on any generation or verification defect
            failure = ValidationIssue(GENERATION_ERROR, f"{type(exc).__name__} while answering")
            abstained = GroundedAnswer(
                (), (), abstained=True, abstain_reason="The answer could not be produced safely."
            )
            return abstained, VerificationReport((), (failure,))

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
            found = list(self._retriever.search(question, [landmark_id], self._text_k))
            extra = self._intent_evidence(question, landmark_id, {hit.chunk_id for hit in found})
            if extra:
                found.extend(extra)
                flags.add(INTENT_EVIDENCE_ADDED)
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

    def _intent_evidence(self, question: str, landmark_id: str, seen: set[str]) -> list[TextEvidence]:
        """Passages the grounded answer policy adds by rule, after the retrieved ones and never instead of
        them. (1) The same search without the landmark's name: retrieval is already restricted to the
        landmark, so its name only crowds out the word the question is about. (2) For a core-fact question
        (what, where, when built, by whom, how big) the landmark's structured statements and opening
        passages. (3) For hours, prices and opening its own guide listing. (4) For a core-fact question the
        passages recorded at corpus build as conflicting with a passage already present. The retriever and
        its ranking are unchanged; added passages rank after the retrieved ones. (5) For a *how many*
        question a search for the counted thing with the landmark's own name."""
        if self._answer_policy is not AnswerPolicy.GROUNDED or not self._widen_evidence:
            return []
        extra: list[TextEvidence] = []
        if self._aliases is not None:
            focused = self._aliases.without_mentions(question, landmark_id)
            if focused and focused != self._aliases.normalised(question):
                extra.extend(self._retriever.search(focused, [landmark_id], self._text_k))
        profile = analyse_question(question, landmark_id, self._aliases)
        intent = profile.intent
        landmark = self._registry.landmark(landmark_id)
        if profile.counted_word and landmark is not None:
            # (5) For "how many X": a search for X together with the landmark's own name. A count for the
            # monument is easily outranked by a count for its site or by the question's other words.
            counted = f"{landmark.name_en} {profile.counted_word}"
            extra.extend(self._retriever.search(counted, [landmark_id], self._text_k))
        if intent in CORE_FACT_INTENTS:
            extra.extend(chunk.as_evidence(0.0) for chunk in self._fact_chunks.get(landmark_id, ()))
            extra.extend(self._retriever.overview(landmark_id, self._text_k))
        elif intent in VISITOR_FACT_INTENTS:
            listings = self._listing_chunks.get(landmark_id, ())[: self._text_k]
            extra.extend(chunk.as_evidence(0.0) for chunk in listings)
        if intent in CORE_FACT_INTENTS:
            # (4) A passage the corpus build recorded as disagreeing with one of these on a measure or a
            # date: without it a disputed value would be quoted as if it were the only one.
            present = seen | {item.chunk_id for item in extra}
            for conflict in self._conflicts:
                if conflict.landmark_id == landmark_id and conflict.chunk_ids & present:
                    extra.extend(
                        self._conflict_chunks[chunk_id].as_evidence(0.0)
                        for chunk_id in sorted(conflict.chunk_ids - present)
                        if chunk_id in self._conflict_chunks
                    )
        added: list[TextEvidence] = []
        for item in extra:
            if item.chunk_id not in seen:
                seen.add(item.chunk_id)
                added.append(item)
        return added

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
