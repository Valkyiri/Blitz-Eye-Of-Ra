"""Gallery build, calibration, evaluation and the end-to-end pipeline on SYNTHETIC colour images."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from eye_of_ra.adapters.image_store import ImageStore, PillowDecoder
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.adapters.recognizers import PrototypeRecognizer
from eye_of_ra.application.build_gallery import build_gallery
from eye_of_ra.application.calibrate import calibrate, calibrate_policy, quantile
from eye_of_ra.application.evaluate_slice import evaluate_policy, evaluate_slice
from eye_of_ra.application.pipeline import NO_PASSAGE_FOR_QUESTION, GalleryProvenance, SlicePipeline
from eye_of_ra.domain.recognition import AbstentionPolicy, Identified, Unknown
from eye_of_ra.domain.records import Split, ViewType
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule
from eye_of_ra.domain.split_access import SplitAccessError
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.composition import load_policy, provenance_from_records
from tests import fakes
from tests.synthetic import synthetic_grant

DECODER = PillowDecoder(max_bytes=5_000_000, max_pixels=50_000_000, allowed_mimes=("image/jpeg",))
LANDMARKS = list(fakes.LANDMARK_COLOURS)


def _site_of(registry: LandmarkRegistry, landmark_id: str) -> str:
    landmark = registry.landmark(landmark_id)
    assert landmark is not None
    return landmark.site_id


def _admitted(store: ImageStore, payload: bytes, **fields: Any) -> dict[str, Any]:
    decoded, _ = DECODER.decode(payload)
    stored = store.save(decoded)
    record: dict[str, Any] = {
        "record_stage": "admitted",
        "image_id": stored.image_id,
        "sha256": stored.sha256,
        "phash": stored.phash,
        "review_status": "reviewed",
        "label_confidence": "certain",
        "source_url": f"https://example.invalid/{stored.image_id}",
        "license": "CC0-1.0",
        "attribution_text": None,
        "view_type": "exterior_wide",
        "source_group_id": fields.pop("group", "wikimedia_commons:synthetic"),
    }
    record.update(fields)
    return record


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> dict[str, Any]:
    store = ImageStore(tmp_path / "store")
    records: list[dict[str, Any]] = []
    seed = 0
    for landmark in LANDMARKS:
        for split, count in (("gallery", 4), ("calib", 2), ("test", 2)):
            for _ in range(count):
                seed += 1
                records.append(
                    _admitted(
                        store,
                        fakes.landmark_jpeg(landmark, seed),
                        label_status="primary",
                        landmark_id=landmark,
                        site_id=_site_of(registry, landmark),
                        split=split,
                        group=f"g{seed}",
                    )
                )
    for split in ("calib", "test"):
        for _ in range(3):
            seed += 1
            records.append(
                _admitted(
                    store,
                    fakes.distractor_jpeg(seed),
                    label_status="distractor_far",
                    landmark_id=None,
                    distractor_category="objects",
                    split=split,
                )
            )
            records.append(
                _admitted(
                    store,
                    fakes.distractor_jpeg(seed + 50),
                    label_status="distractor_near",
                    landmark_id=None,
                    distractor_category="Category:Ramesseum",
                    split=split,
                )
            )
    seed += 1
    records.append(
        _admitted(
            store,
            fakes.distractor_jpeg(seed),
            label_status="ambiguous",
            landmark_id=None,
            site_id="site_giza_necropolis",
            split="test",
        )
    )
    encoder = fakes.ColourEncoder()
    build = build_gallery(records, store, encoder)
    index = NumpyGalleryIndex(
        np.asarray(build.vectors, dtype=np.float32), build.image_ids, build.landmark_ids, build.model_id
    )
    return {"store": store, "records": records, "encoder": encoder, "index": index, "build": build}


def test_gallery_build_embeds_only_certain_gallery_records(world: dict[str, Any]) -> None:
    build = world["build"]
    assert build.model_id == "fake:colour-quadrants"
    assert dict(build.per_landmark) == dict.fromkeys(LANDMARKS, 4)
    assert build.missing_files == []
    assert world["index"].size == 16 and world["index"].dimension == 12


def test_index_round_trip_and_search(world: dict[str, Any], tmp_path: Path) -> None:
    index: NumpyGalleryIndex = world["index"]
    index.save(tmp_path / "gallery")
    loaded = NumpyGalleryIndex.load(tmp_path / "gallery")
    query = world["encoder"].encode([DECODER.decode(fakes.landmark_jpeg("lm_great_sphinx", 999))[0]])[0]
    hits = loaded.search(query, k=3)
    assert len(hits) == 3 and hits[0].landmark_id == "lm_great_sphinx"
    assert hits[0].similarity >= hits[1].similarity >= hits[2].similarity
    assert NumpyGalleryIndex(np.zeros((0, 12), dtype=np.float32), [], [], "m").search(query, 3) == []
    with pytest.raises(ValueError, match="align"):
        NumpyGalleryIndex(np.zeros((2, 3), dtype=np.float32), ["a"], ["b"], "m")


def test_calibration_fits_thresholds_and_reports_rates(
    world: dict[str, Any], registry: LandmarkRegistry
) -> None:
    sites = {landmark.id: landmark.site_id for landmark in registry.landmarks}
    policy, report = calibrate(world["records"], world["store"], world["encoder"], world["index"], sites)
    assert -1.0 <= policy.min_similarity <= 1.0 and policy.min_margin >= 0.0
    assert report["in_distribution"]["n"] == 8 and report["in_distribution"]["top1_identity_correct"] == 8
    assert set(report["distractors"]) == {"distractor_far", "distractor_near"}
    assert quantile([3.0, 1.0, 2.0], 0.0) == 1.0 and quantile([3.0, 1.0, 2.0], 1.0) == 3.0
    with pytest.raises(ValueError):
        quantile([], 0.5)


def test_evaluation_identifies_in_set_images_and_rejects_distractors(
    world: dict[str, Any], registry: LandmarkRegistry
) -> None:
    sites = {landmark.id: landmark.site_id for landmark in registry.landmarks}
    policy, _ = calibrate(world["records"], world["store"], world["encoder"], world["index"], sites)
    with pytest.raises(SplitAccessError, match="frozen test split"):
        evaluate_slice(
            world["records"], world["store"], world["encoder"], world["index"], policy, registry, Split.TEST
        )
    report = evaluate_slice(
        world["records"],
        world["store"],
        world["encoder"],
        world["index"],
        policy,
        registry,
        Split.TEST,
        access=synthetic_grant(),
    )
    assert report["primary"]["n"] == 8
    assert report["primary"]["wrong"] == 0 and report["confusions"] == []
    assert report["primary"]["correct"] + report["primary"]["abstained"] == 8
    assert (
        report["primary"]["accuracy_identified"] >= 0.5
    )  # calib thresholds from 8 images may abstain on noise
    assert report["primary"]["recall_at_5"] == 1.0
    assert report["distractors"]["distractor_far"]["false_acceptance_rate"] == 0.0
    assert report["ambiguous"]["n"] == 1 and report["ambiguous"]["site_or_abstain_rate"] in (0.0, 1.0)
    assert set(report["per_landmark"]) == set(LANDMARKS)


def _pipeline(world: dict[str, Any], registry: LandmarkRegistry, policy: AbstentionPolicy) -> SlicePipeline:
    provenance = {
        record["image_id"]: GalleryProvenance(
            record["image_id"],
            record["landmark_id"],
            ViewType.EXTERIOR_WIDE,
            record["source_url"],
            record["license"],
            None,
        )
        for record in world["records"]
        if record.get("split") == "gallery"
    }
    chunks = [fakes.chunk(landmark, 0, f"Overview of {landmark} built long ago.") for landmark in LANDMARKS]
    chunks.append(fakes.chunk("lm_great_sphinx", 1, "The sphinx was carved from limestone bedrock."))
    return SlicePipeline(
        registry, world["encoder"], world["index"], fakes.FakeRetriever(chunks), policy, provenance
    )


def test_pipeline_identifies_and_answers_with_verified_citations(
    world: dict[str, Any], registry: LandmarkRegistry
) -> None:
    pipeline = _pipeline(world, registry, AbstentionPolicy(0.5, 0.05))
    image, _ = DECODER.decode(fakes.landmark_jpeg("lm_great_sphinx", 4242))
    result = pipeline.answer(image)
    assert isinstance(result.decision, Identified) and result.decision.top.landmark_id == "lm_great_sphinx"
    assert result.pack.visual and all(item.landmark_id == "lm_great_sphinx" for item in result.pack.visual)
    assert result.pack.text and not result.answer.abstained
    assert result.verification == () and "[V1]" in result.answer.text and "[T1]" in result.answer.text


def test_pipeline_question_path_and_missing_passage_flag(
    world: dict[str, Any], registry: LandmarkRegistry
) -> None:
    pipeline = _pipeline(world, registry, AbstentionPolicy(0.5, 0.05))
    image, _ = DECODER.decode(fakes.landmark_jpeg("lm_great_sphinx", 7))
    answered = pipeline.answer(image, "What is it carved from?")
    assert any("limestone" in item.text for item in answered.pack.text)
    unanswered = pipeline.answer(image, "Who painted the ceiling?")
    assert NO_PASSAGE_FOR_QUESTION in unanswered.pack.coverage_flags
    assert len(unanswered.answer.sentences) == 2 and not unanswered.answer.abstained  # no passage quoted


def test_pipeline_abstains_on_distractors(world: dict[str, Any], registry: LandmarkRegistry) -> None:
    pipeline = _pipeline(world, registry, AbstentionPolicy(0.9, 0.05))
    image, _ = DECODER.decode(fakes.distractor_jpeg(3))
    result = pipeline.answer(image)
    assert isinstance(result.decision, Unknown)
    assert result.answer.abstained and result.pack.visual == () and result.pack.text == ()
    assert pipeline.identify(image)[0].__class__ is Unknown


def _recognizer_world(world: dict[str, Any]) -> tuple[dict[str, tuple[float, ...]], PrototypeRecognizer]:
    index: NumpyGalleryIndex = world["index"]
    recognizer = PrototypeRecognizer()
    recognizer.fit(index.vectors, index.landmark_ids)
    return dict(zip(index.image_ids, index.vectors, strict=True)), recognizer


def test_calibrate_policy_and_evaluate_policy_report_the_versioned_configuration(
    world: dict[str, Any], registry: LandmarkRegistry
) -> None:
    gallery_vectors, recognizer = _recognizer_world(world)
    sites = {landmark.id: landmark.site_id for landmark in registry.landmarks}
    policy, report = calibrate_policy(
        world["records"],
        world["store"],
        world["encoder"],
        gallery_vectors,
        recognizer,
        ScoreRule.MAX_SCORE,
        LANDMARKS,
        sites,
        dataset={"dataset_version": "0.9.0"},
    )
    assert report["format_version"] == 2 and report["recognizer"] == "prototype"
    assert report["rule"] == "max_score" and report["threshold"] == policy.threshold
    assert report["calib"]["n_known"] == 2 * len(LANDMARKS) and report["dataset"] == {
        "dataset_version": "0.9.0"
    }
    evaluation = evaluate_policy(
        world["records"],
        world["store"],
        world["encoder"],
        gallery_vectors,
        recognizer,
        policy,
        registry,
        LANDMARKS,
        Split.TEST,
        access=synthetic_grant(),
    )
    assert evaluation["n_known"] == 2 * len(LANDMARKS) and evaluation["ambiguous"]["n"] == 1
    assert evaluation["far_ood"]["n"] == 3 and evaluation["near_ood"]["n"] == 3
    assert set(evaluation["intervals_95"]) >= {"false_rejection_rate", "near_false_acceptance_rate"}
    assert evaluation["policy"]["rule"] == "max_score" and evaluation["recognizer"] == "prototype"


def test_evaluate_policy_refuses_the_reserved_holdout_split(
    world: dict[str, Any], registry: LandmarkRegistry
) -> None:
    gallery_vectors, recognizer = _recognizer_world(world)
    policy = RecognitionPolicy(rule=ScoreRule.MAX_SCORE, threshold=0.5)
    with pytest.raises(ValueError, match="holdout"):
        evaluate_policy(
            world["records"],
            world["store"],
            world["encoder"],
            gallery_vectors,
            recognizer,
            policy,
            registry,
            LANDMARKS,
            split=Split.HOLDOUT,
        )


def test_pipeline_with_a_recognizer_policy_identifies_abstains_and_exposes_metadata(
    world: dict[str, Any], registry: LandmarkRegistry
) -> None:
    _gallery_vectors, recognizer = _recognizer_world(world)
    pipeline = SlicePipeline(
        registry=registry,
        encoder=world["encoder"],
        index=world["index"],
        retriever=fakes.FakeRetriever(
            [fakes.chunk("lm_great_sphinx", 0, "The Great Sphinx is carved from limestone.")]
        ),
        policy=RecognitionPolicy(ScoreRule.COMBINED, threshold=0.6),
        provenance=provenance_from_records(world["records"]),
        recognizer=recognizer,
        policy_metadata={"dataset_dataset_version": "0.9.0"},
    )
    image, _ = DECODER.decode(fakes.landmark_jpeg("lm_great_sphinx", 4242))
    result = pipeline.answer(image)
    assert isinstance(result.decision, Identified) and result.decision.top.landmark_id == "lm_great_sphinx"
    assert result.pack.visual and not result.answer.abstained
    strict = SlicePipeline(
        registry=registry,
        encoder=world["encoder"],
        index=world["index"],
        retriever=fakes.FakeRetriever([]),
        policy=RecognitionPolicy(ScoreRule.MAX_SCORE, threshold=1.01),
        provenance={},
        recognizer=recognizer,
    )
    assert isinstance(strict.identify(image)[0], Unknown)
    assert (
        pipeline.policy_metadata["recognizer"] == "prototype"
        and pipeline.policy_metadata["rule"] == "combined"
    )
    assert pipeline.policy_metadata["dataset_dataset_version"] == "0.9.0"
    with pytest.raises(ValueError, match="fitted recognizer"):
        SlicePipeline(
            registry=registry,
            encoder=world["encoder"],
            index=world["index"],
            retriever=fakes.FakeRetriever([]),
            policy=RecognitionPolicy(ScoreRule.MAX_SCORE, threshold=0.5),
            provenance={},
        )


def test_load_policy_reads_both_calibration_formats(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"min_similarity": 0.66, "min_margin": 0.08}), encoding="utf-8")
    loaded = load_policy(legacy)
    assert isinstance(loaded.policy, AbstentionPolicy) and loaded.recognizer_name is None
    current = tmp_path / "v2.json"
    current.write_text(
        json.dumps(
            {
                "format_version": 2,
                "recognizer": "top3_mean",
                "rule": "margin",
                "threshold": 0.12,
                "min_margin": 0.0,
                "score_floor": -1.0,
                "encoder": "timm:x@224",
                "dataset": {"dataset_version": "0.2.0", "split_version": "splits-slice-0.2.0-seed20261109"},
            }
        ),
        encoding="utf-8",
    )
    loaded = load_policy(current)
    assert isinstance(loaded.policy, RecognitionPolicy) and loaded.policy.rule is ScoreRule.MARGIN
    assert loaded.recognizer_name == "top3_mean"
    assert (
        loaded.metadata["encoder"] == "timm:x@224" and loaded.metadata["dataset_dataset_version"] == "0.2.0"
    )
