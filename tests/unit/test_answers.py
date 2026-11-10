"""Grounded answer composition and citation verification (FR-6, FR-7, AC-8, AC-9)."""

from __future__ import annotations

from eye_of_ra.domain.answers import Citation, GroundedAnswer, compose_answer, verify_citations
from eye_of_ra.domain.evidence import EvidencePack, ImageEvidence
from eye_of_ra.domain.recognition import Hypothesis, Identified, Unknown, UnknownReason
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from tests import fakes

LANDMARK = "lm_qaitbay_citadel"


def _identified() -> Identified:
    return Identified((Hypothesis(LANDMARK, "site_qaitbay", 0.92, 0.8),), confidence=0.8)


def _visual(image_id: str = "img_0000000000000001") -> ImageEvidence:
    return ImageEvidence(image_id, LANDMARK, 0.92, ViewType.FACADE, "https://example.invalid/a", "CC0-1.0")


def test_identified_answer_cites_visual_and_text_evidence(registry: LandmarkRegistry) -> None:
    text = fakes.chunk(
        LANDMARK, 0, "The Citadel of Qaitbay is a 15th-century fortress. It stands on the harbour."
    )
    pack = EvidencePack(_identified(), (_visual(),), (text.as_evidence(0.0),))
    answer = compose_answer(pack, registry)
    assert not answer.abstained
    assert answer.sentences[0].startswith("This photograph shows the Citadel of Qaitbay")
    assert "[V1]" in answer.sentences[0]
    assert answer.sentences[1].startswith("The match score is 0.80 on a scale from 0 at the acceptance")
    assert "not a probability that the identification is right" in answer.sentences[1]
    assert "calibrated" not in answer.sentences[1] and "confidence" not in answer.sentences[1]
    assert "1 reference photograph by unrecorded photographers" in answer.sentences[1]
    assert answer.sentences[2].endswith("[T1]")
    assert answer.labels == {"V1": "img_0000000000000001", "T1": text.chunk_id}
    assert verify_citations(answer, pack) == []


def test_unknown_decision_abstains_with_reason(registry: LandmarkRegistry) -> None:
    pack = EvidencePack(Unknown(UnknownReason.LOW_SIMILARITY), (), ())
    answer = compose_answer(pack, registry)
    assert answer.abstained
    assert "No landmark" in (answer.abstain_reason or "")
    assert answer.text == ""
    assert verify_citations(answer, pack) == []


def test_identified_without_supporting_image_abstains(registry: LandmarkRegistry) -> None:
    pack = EvidencePack(_identified(), (), ())
    answer = compose_answer(pack, registry)
    assert answer.abstained
    assert "No reference image" in (answer.abstain_reason or "")


def test_question_without_passages_yields_identification_only(registry: LandmarkRegistry) -> None:
    pack = EvidencePack(_identified(), (_visual(),), (), frozenset({"no_passage_for_question"}))
    answer = compose_answer(pack, registry, question="When was it built?")
    assert len(answer.sentences) == 2  # identification and confidence; nothing uncited
    assert verify_citations(answer, pack) == []


def test_verifier_flags_uncited_and_invalid_citations() -> None:
    pack = EvidencePack(_identified(), (_visual(),), ())
    answer = GroundedAnswer(
        sentences=("A sentence with no citation.", "A sentence with a bad label [T9]."),
        citations=(Citation("T9", "chk_missing", 1),),
        abstained=False,
    )
    codes = sorted(issue.code for issue in verify_citations(answer, pack))
    assert codes == ["ANS-INVALID-CITATION", "ANS-UNCITED"]


def test_long_passage_is_quoted_up_to_the_limit(registry: LandmarkRegistry) -> None:
    long_text = " ".join(f"Sentence number {i} about the fortress." for i in range(40))
    pack = EvidencePack(_identified(), (_visual(),), (fakes.chunk(LANDMARK, 0, long_text).as_evidence(0.0),))
    answer = compose_answer(pack, registry)
    assert len(answer.sentences[2]) <= 330
    assert answer.sentences[2].endswith("[T1]")
