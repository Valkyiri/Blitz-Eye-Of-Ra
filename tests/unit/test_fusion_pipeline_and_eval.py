"""Pipeline fusion policies, validated provenance loading, gallery vector access and the fusion evaluation
use case, all on SYNTHETIC images, embeddings and corpus text."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from eye_of_ra.adapters.image_store import ImageStore, PillowDecoder
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.application.fusion_eval import evaluate_fusion, examples_from_records, near_duplicate_pairs
from eye_of_ra.application.pipeline import ABSTAINED, SlicePipeline
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answers import AnswerPolicy
from eye_of_ra.domain.corpus import CorpusChunk
from eye_of_ra.domain.fusion import (
    LOW_CONFIDENCE_IDENTIFICATION,
    PASSAGE_NAMES_OTHER_LANDMARK,
    SITE_LEVEL_HINT,
)
from eye_of_ra.domain.recognition import AbstentionPolicy, Identified, Unknown
from eye_of_ra.domain.records import Split, ViewType
from eye_of_ra.domain.retrieval_metrics import EvalQuestion
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.visual_evidence import (
    NEAR_DUPLICATES_SUPPRESSED,
    VISUAL_EVIDENCE_SINGLE_GROUP,
    FusionPolicy,
    GalleryProvenance,
)
from eye_of_ra.interfaces.composition import load_provenance, provenance_from_records
from tests import fakes

DECODER = PillowDecoder(max_bytes=5_000_000, max_pixels=50_000_000, allowed_mimes=("image/jpeg",))
SPHINX = "lm_great_sphinx"
QAITBAY = "lm_qaitbay_citadel"
MENTION_TEXT = "The Pyramid of Khafre stands behind the Sphinx; its causeway passes the Sphinx temple."


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> dict[str, Any]:
    """Three gallery images per landmark from two photographers; seeds 1 and 2 share a perceptual hash."""
    store = ImageStore(tmp_path)
    encoder = fakes.ColourEncoder()
    vectors, ids, landmarks, provenance = [], [], [], {}
    for landmark in fakes.LANDMARK_COLOURS:
        for seed in range(3):
            decoded, _ = DECODER.decode(fakes.landmark_jpeg(landmark, seed))
            stored = store.save(decoded)
            vectors.append(encoder.encode([decoded])[0])
            ids.append(stored.image_id)
            landmarks.append(landmark)
            group = f"{landmark}:g{min(seed, 1)}"
            phash = "ffffffffffffffff" if seed in (1, 2) else "0000000000000000"
            provenance[stored.image_id] = GalleryProvenance(
                stored.image_id,
                landmark,
                ViewType.FACADE,
                "https://example.invalid/x",
                "CC0-1.0",
                None,
                group,
                phash,
            )
    index = NumpyGalleryIndex(np.asarray(vectors, dtype=np.float32), ids, landmarks, encoder.model_id)
    chunks = [
        fakes.chunk(
            SPHINX, 0, "The Great Sphinx is a limestone statue on the Giza Plateau carved under Khafre."
        ),
        CorpusChunk(
            "chk_mention001",
            "wiki:Giza@1",
            SPHINX,
            0,
            MENTION_TEXT,
            "https://example.invalid/g",
            "CC-BY-SA-4.0",
            "A",
            scope="mention",
        ),
        fakes.chunk(QAITBAY, 0, "The Citadel of Qaitbay was built in 1477 on the site of the lighthouse."),
    ]
    return {
        "registry": registry,
        "encoder": encoder,
        "index": index,
        "provenance": provenance,
        "chunks": chunks,
        "store": store,
        "ids": ids,
    }


def _pipeline(world: dict[str, Any], policy: FusionPolicy, **extra: Any) -> SlicePipeline:
    # Synthetic colour embeddings of one landmark are near-identical, so the cosine rule is disabled here and
    # only the perceptual-hash rule separates duplicates; the cosine rule has its own test in the domain.
    extra.setdefault("near_duplicate_similarity", 1.01)
    # These tests concern fusion; the answer is the Milestone 4 to 7 template so its behaviour stays pinned.
    extra.setdefault("answer_policy", AnswerPolicy.TEMPLATE)
    return SlicePipeline(
        world["registry"],
        world["encoder"],
        world["index"],
        fakes.FakeRetriever(world["chunks"]),
        AbstentionPolicy(0.5, 0.05),
        world["provenance"],
        aliases=AliasTable.from_registry(world["registry"]),
        fusion_policy=policy,
        **extra,
    )


def test_numpy_index_exposes_stored_vectors(world: dict[str, Any]) -> None:
    index: NumpyGalleryIndex = world["index"]
    first = index.vector_of(world["ids"][0])
    assert first is not None and len(first) == index.dimension and abs(sum(v * v for v in first) - 1) < 1e-4
    assert index.vector_of("img_missing") is None


def test_diverse_policy_changes_evidence_but_never_the_decision(world: dict[str, Any]) -> None:
    image = DECODER.decode(fakes.landmark_jpeg(SPHINX, 77))[0]
    baseline = _pipeline(world, FusionPolicy.BASELINE).answer(image)
    diverse = _pipeline(world, FusionPolicy.DIVERSE).answer(image)
    assert isinstance(baseline.decision, Identified) and baseline.decision == diverse.decision
    assert baseline.hits == diverse.hits
    assert len(baseline.pack.visual) == 3 and len(diverse.pack.visual) == 2  # one hash duplicate suppressed
    assert NEAR_DUPLICATES_SUPPRESSED in diverse.pack.coverage_flags
    assert NEAR_DUPLICATES_SUPPRESSED not in baseline.pack.coverage_flags
    assert {item.source_group_id for item in diverse.pack.visual} == {f"{SPHINX}:g0", f"{SPHINX}:g1"}
    assert all(item.rank is not None for item in diverse.pack.visual)
    assert VISUAL_EVIDENCE_SINGLE_GROUP not in diverse.pack.coverage_flags
    assert baseline.pack.site_hint is None and diverse.pack.site_hint is None
    assert diverse.answer.sentences[1].startswith("The calibrated recognition confidence")
    assert diverse.verification == () and baseline.verification == ()


def test_diverse_policy_annotates_and_withholds_related_landmark_passages(world: dict[str, Any]) -> None:
    image = DECODER.decode(fakes.landmark_jpeg(SPHINX, 78))[0]
    result = _pipeline(world, FusionPolicy.DIVERSE).answer(image, "Which pyramid stands behind the Sphinx?")
    mention = next(item for item in result.pack.text if item.chunk_id == "chk_mention001")
    assert mention.related_landmark_ids == ("lm_khafre_pyramid",)
    assert PASSAGE_NAMES_OTHER_LANDMARK in result.pack.coverage_flags
    assert not any(
        "causeway" in sentence for sentence in result.answer.sentences
    )  # withheld, not asked about
    asked = _pipeline(world, FusionPolicy.DIVERSE).answer(image, "Where is the Pyramid of Khafre?")
    assert any("causeway" in sentence for sentence in asked.answer.sentences)  # asked about Khafre: quotable
    baseline = _pipeline(world, FusionPolicy.BASELINE).answer(
        image, "Which pyramid stands behind the Sphinx?"
    )
    assert all(item.related_landmark_ids == () for item in baseline.pack.text)
    assert PASSAGE_NAMES_OTHER_LANDMARK not in baseline.pack.coverage_flags


def test_low_confidence_identification_is_flagged_not_hidden(world: dict[str, Any]) -> None:
    image = DECODER.decode(fakes.landmark_jpeg(QAITBAY, 5))[0]
    result = _pipeline(world, FusionPolicy.DIVERSE, low_confidence=1.01).answer(image)
    assert isinstance(result.decision, Identified)
    assert LOW_CONFIDENCE_IDENTIFICATION in result.pack.coverage_flags
    assert not result.answer.abstained and "confidence" in result.answer.sentences[1]


def test_unknown_images_keep_an_empty_pack_under_both_policies(world: dict[str, Any]) -> None:
    image = DECODER.decode(fakes.distractor_jpeg(2))[0]
    for policy in FusionPolicy:
        result = _pipeline(world, policy).answer(image, "What is this?")
        assert isinstance(result.decision, Unknown)
        assert result.pack.visual == () and result.pack.text == () and ABSTAINED in result.pack.coverage_flags
        assert result.answer.abstained and SITE_LEVEL_HINT not in result.pack.coverage_flags


def test_load_provenance_fails_closed_per_record() -> None:
    good: dict[str, Any] = {
        "record_stage": "admitted",
        "label_status": "primary",
        "split": "gallery",
        "label_confidence": "certain",
        "image_id": "img_000000000000000a",
        "landmark_id": SPHINX,
        "view_type": "facade",
        "source_url": "https://commons.wikimedia.org/wiki/File:A.jpg",
        "license": "CC-BY-SA-4.0",
        "attribution_text": "Someone, CC BY-SA 4.0",
        "source_group_id": "wikimedia_commons:someone",
        "phash": "abcd",
    }
    records: list[dict[str, Any]] = [
        good,
        {**good, "image_id": "img_000000000000000b", "source_url": "not a url"},
        {**good, "image_id": "img_000000000000000c", "license": "CC-BY-NC-4.0"},
        {**good, "image_id": "img_000000000000000d", "attribution_text": None},
        {**good, "image_id": "img_000000000000000e", "license": "CC0-1.0", "attribution_text": None},
        {**good, "image_id": "img_000000000000000f", "view_type": "hologram"},
        {**good, "image_id": "img_0000000000000010", "split": "test"},
    ]
    loaded = load_provenance(records)
    assert set(loaded.valid) == {"img_000000000000000a", "img_000000000000000e"}
    assert loaded.excluded == {
        "img_000000000000000b": "invalid source_url",
        "img_000000000000000c": "license 'CC-BY-NC-4.0' not admissible",
        "img_000000000000000d": "missing attribution",
        "img_000000000000000f": "unknown view_type 'hologram'",
    }
    assert loaded.valid["img_000000000000000a"].source_group_id == "wikimedia_commons:someone"
    assert loaded.valid["img_000000000000000a"].phash == "abcd"
    assert set(provenance_from_records(records)) == set(loaded.valid)


def _record(**fields: Any) -> dict[str, Any]:
    return {"record_stage": "admitted", "split": "val", "label_status": "primary", **fields}


def test_examples_from_records_refuse_frozen_splits_and_keep_distractors() -> None:
    records = [
        _record(image_id="a", landmark_id=SPHINX, site_id="s", source_group_id="g1"),
        _record(
            image_id="b",
            landmark_id=None,
            split="calib",
            label_status="distractor_near",
            source_group_id="g2",
        ),
        _record(image_id="c", landmark_id="lm_not_in_slice", source_group_id="g3"),
        _record(image_id="d", landmark_id=SPHINX, record_stage="candidate"),
        _record(image_id="e", landmark_id=SPHINX, source_group_id="g4"),
    ]
    embeddings = {"a": (1.0, 0.0), "b": (0.0, 1.0), "c": (1.0, 0.0)}  # e has no cached vector
    examples = examples_from_records(records, embeddings, [Split.VAL, Split.CALIB], [SPHINX, QAITBAY])
    assert [e.image_id for e in examples] == ["a", "b"]
    assert examples[0].is_known and not examples[1].is_known and examples[1].source_group_id == "g2"
    for forbidden in (Split.TEST, Split.HOLDOUT):
        with pytest.raises(ValueError, match="frozen test / holdout"):
            examples_from_records(records, embeddings, [Split.VAL, forbidden], [SPHINX])


def test_near_duplicate_pair_counting() -> None:
    vectors = {"a": (1.0, 0.0), "b": (0.99, 0.14), "c": (0.0, 1.0)}
    phash: dict[str, str | None] = {"a": "ffff", "b": "0000", "c": "ffff"}
    assert near_duplicate_pairs(["a", "b", "c"], vectors, phash) == 2  # a~b cosine, a~c hash, b~c 16 bits
    assert near_duplicate_pairs(["a"], vectors, phash) == 0


def test_evaluate_fusion_reports_denominators_agreement_and_evidence_quality(world: dict[str, Any]) -> None:
    encoder = world["encoder"]
    records: list[dict[str, Any]] = []
    embeddings: dict[str, tuple[float, ...]] = {}
    for landmark in (SPHINX, QAITBAY):
        for seed in range(2):
            decoded, _ = DECODER.decode(fakes.landmark_jpeg(landmark, 100 + seed))
            image_id = f"img_{landmark[3:9]}{seed}"
            records.append(
                _record(
                    image_id=image_id,
                    landmark_id=landmark,
                    site_id="s",
                    source_group_id=f"{landmark}:q{seed}",
                )
            )
            embeddings[image_id] = encoder.encode([decoded])[0]
    decoded, _ = DECODER.decode(fakes.distractor_jpeg(9))
    records.append(
        _record(
            image_id="img_far",
            landmark_id=None,
            split="calib",
            label_status="distractor_far",
            source_group_id="far",
        )
    )
    embeddings["img_far"] = encoder.encode([decoded])[0]
    examples = examples_from_records(records, embeddings, [Split.VAL, Split.CALIB], [SPHINX, QAITBAY])
    questions = [
        EvalQuestion("q1", "Who carved the Sphinx?", SPHINX, (world["chunks"][0].chunk_id,), "history"),
        EvalQuestion(
            "q2", "Which pyramid stands behind the Sphinx?", SPHINX, ("chk_mention001",), "ambiguous"
        ),
        EvalQuestion("q3", "When was the citadel built?", QAITBAY, (world["chunks"][2].chunk_id,), "history"),
        EvalQuestion("q4", "Ticket price?", QAITBAY, (), "unsupported", expected="abstain"),
    ]
    index: NumpyGalleryIndex = world["index"]
    gallery_vectors = dict(zip(index.image_ids, index.vectors, strict=True))
    gallery_phash: dict[str, str | None] = {
        image_id: item.phash for image_id, item in world["provenance"].items()
    }
    pipelines = {policy.value: _pipeline(world, policy) for policy in FusionPolicy}
    report = evaluate_fusion(
        pipelines,
        examples,
        questions,
        gallery_vectors=gallery_vectors,
        gallery_phash=gallery_phash,
        aliases=AliasTable.from_registry(world["registry"]),
        k=5,
        max_questions_per_image=2,
    )
    assert report["examples"]["total"] == 5
    assert report["examples"]["by_label_status"] == {"primary": 4, "distractor_far": 1}
    assert report["decision_agreement"] == {"diverse": {"compared": 5, "differences": 0}}
    for name in ("baseline", "diverse"):
        known = report["policies"][name]["known"]
        assert known["n"] == 4 and known["visual_recall@5"]["hits"] == 4 and known["identified_correct"] == 4
        assert report["policies"][name]["distractors"]["distractor_far"]["abstained_with_empty_pack"] == 1
        assert report["policies"][name]["questions"]["runs"] == 6  # 2 Sphinx + 1 Qaitbay question per image
        assert report["policies"][name]["questions"]["unsupported_citations"] == 0
    baseline, diverse = report["policies"]["baseline"], report["policies"]["diverse"]
    assert baseline["evidence"]["near_duplicate_pairs_inside_packs"] > 0
    assert (
        diverse["evidence"]["near_duplicate_pairs_inside_packs"]
        < baseline["evidence"]["near_duplicate_pairs_inside_packs"]
    )
    assert (
        diverse["evidence"]["mean_distinct_photographers"]
        >= baseline["evidence"]["mean_distinct_photographers"]
    )
    assert baseline["questions"]["quoted_passages_naming_other_landmark"] > 0
    assert diverse["questions"]["quoted_passages_naming_other_landmark"] == 0
    assert diverse["questions"]["text_recall"]["hits"] == baseline["questions"]["text_recall"]["hits"]
