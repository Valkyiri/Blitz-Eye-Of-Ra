"""Use case: the end-to-end slice pipeline (ARCHITECTURE.md §3 steps 2-7).

image -> encode -> nearest-neighbour recognition with abstention -> visual evidence -> text evidence -> typed
evidence pack -> deterministic grounded answer -> citation verification.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from eye_of_ra.domain.answers import GroundedAnswer, compose_answer, verify_citations
from eye_of_ra.domain.errors import ValidationIssue
from eye_of_ra.domain.evidence import EvidencePack, ImageEvidence, TextEvidence
from eye_of_ra.domain.images import DecodedImage
from eye_of_ra.domain.ports import GalleryIndex, ImageEncoder, TextRetriever
from eye_of_ra.domain.recognition import AbstentionPolicy, GalleryHit, Identified, RecognitionDecision
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.taxonomy import LandmarkRegistry

NO_PASSAGE_FOR_QUESTION = "no_passage_for_question"
NO_TEXT_EVIDENCE = "no_text_evidence"
ABSTAINED = "abstained"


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
        policy: AbstentionPolicy,
        provenance: Mapping[str, GalleryProvenance],
        *,
        search_k: int = 20,
        visual_k: int = 5,
        text_k: int = 3,
    ) -> None:
        self._registry = registry
        self._encoder = encoder
        self._index = index
        self._retriever = retriever
        self._policy = policy
        self._provenance = provenance
        self._sites = {landmark.id: landmark.site_id for landmark in registry.landmarks}
        self._search_k = search_k
        self._visual_k = visual_k
        self._text_k = text_k

    @property
    def model_id(self) -> str:
        return self._encoder.model_id

    @property
    def gallery_size(self) -> int:
        return self._index.size

    def identify(self, image: DecodedImage) -> tuple[RecognitionDecision, tuple[GalleryHit, ...]]:
        vector = self._encoder.encode([image])[0]
        hits = tuple(self._index.search(vector, self._search_k))
        return self._policy.decide(hits, self._sites), hits

    def answer(self, image: DecodedImage, question: str | None = None) -> PipelineResult:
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
        if question and question.strip():
            text = tuple(self._retriever.search(question, [landmark_id], self._text_k))
            if not text:
                flags.add(NO_PASSAGE_FOR_QUESTION)
        else:
            text = tuple(self._retriever.overview(landmark_id, self._text_k))
        if not text:
            flags.add(NO_TEXT_EVIDENCE)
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
