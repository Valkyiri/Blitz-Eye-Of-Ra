"""Recognizers, embedding cache and the benchmark use case on a SYNTHETIC embedding world."""

from __future__ import annotations

import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.embeddings_io import list_embedding_model_ids, load_embeddings, save_embeddings
from eye_of_ra.adapters.recognizers import (
    LinearProbeRecognizer,
    NearestNeighbourRecognizer,
    PrototypeRecognizer,
    TopKMeanRecognizer,
    make_recognizer,
)
from eye_of_ra.application.benchmark import (
    Candidate,
    fit_and_score,
    fit_policy,
    run_benchmark,
    select_candidate,
)
from eye_of_ra.application.embed import embed_records
from eye_of_ra.domain.embeddings import EmbeddingSet
from eye_of_ra.domain.records import Split
from eye_of_ra.domain.scoring import ScoreRule
from eye_of_ra.domain.split_access import SplitAccessError, require_access
from tests.synthetic import synthetic_grant

IDENTITIES = ("lm_a", "lm_b", "lm_c")
SITES = {"lm_a": "site_a", "lm_b": "site_b", "lm_c": "site_c"}
DIM = 8


def _unit(values: list[float]) -> tuple[float, ...]:
    norm = sum(v * v for v in values) ** 0.5
    return tuple(v / norm for v in values)


def _sample(rng: random.Random, centre: int, noise: float) -> tuple[float, ...]:
    values = [rng.gauss(0.0, noise) for _ in range(DIM)]
    values[centre] += 1.0
    return _unit(values)


def _world(seed: int = 3) -> tuple[list[dict[str, Any]], EmbeddingSet]:
    """Three well-separated identities, a near-OOD cluster between two of them and far-OOD noise."""
    rng = random.Random(seed)  # noqa: S311 - deterministic synthetic data
    records: list[dict[str, Any]] = []
    vectors: dict[str, tuple[float, ...]] = {}
    counter = 0

    def add(
        split: str, status: str, landmark: str | None, vector: tuple[float, ...], group: str, **extra: Any
    ) -> None:
        nonlocal counter
        counter += 1
        image_id = f"img_{counter:016x}"
        records.append(
            {
                "record_stage": "admitted",
                "image_id": image_id,
                "split": split,
                "label_status": status,
                "landmark_id": landmark,
                "site_id": SITES.get(landmark or "", "site_giza"),
                "source_group_id": group,
                "label_confidence": "certain" if status == "primary" else None,
                **extra,
            }
        )
        vectors[image_id] = vector

    for index, landmark in enumerate(IDENTITIES):
        for split, count in (("gallery", 12), ("val", 6), ("calib", 6), ("test", 8), ("holdout", 3)):
            for n in range(count):
                add(split, "primary", landmark, _sample(rng, index, 0.25), f"{landmark}-{split}-g{n % 3}")
    for split, count in (("calib", 8), ("test", 8)):
        for n in range(count):
            mixed = [a + b for a, b in zip(_sample(rng, 0, 0.3), _sample(rng, 1, 0.3), strict=True)]
            add(
                split,
                "distractor_near",
                None,
                _unit(mixed),
                f"near-{split}-g{n % 4}",
                distractor_category="Category:Near",
            )
            add(
                split,
                "distractor_far",
                None,
                _sample(rng, 6, 0.6),
                f"far-{split}-g{n % 4}",
                distractor_category="Category:Far",
            )
    for n in range(4):
        add("test", "ambiguous", None, _sample(rng, 0, 0.4), f"amb-g{n % 2}")
    ids = sorted(vectors)
    return records, EmbeddingSet("fake:test", ids, [vectors[i] for i in ids], seconds_per_image=0.001)


@pytest.mark.parametrize(
    "recognizer",
    [
        NearestNeighbourRecognizer(),
        PrototypeRecognizer(),
        TopKMeanRecognizer(3),
        LinearProbeRecognizer(epochs=150),
    ],
)
def test_every_recognizer_ranks_the_true_identity_first_on_clean_samples(recognizer: Any) -> None:
    records, embeddings = _world()
    vectors = embeddings.as_mapping()
    gallery = [r for r in records if r["split"] == "gallery"]
    recognizer.fit([vectors[r["image_id"]] for r in gallery], [r["landmark_id"] for r in gallery])
    val = [r for r in records if r["split"] == "val"]
    correct = sum(
        1
        for r in val
        if max(recognizer.scores(vectors[r["image_id"]]).items(), key=lambda kv: kv[1])[0] == r["landmark_id"]
    )
    assert correct == len(val)
    scores = recognizer.scores(vectors[val[0]["image_id"]])
    assert set(scores) == set(IDENTITIES)
    if isinstance(recognizer, LinearProbeRecognizer):
        assert sum(scores.values()) == pytest.approx(1.0) and recognizer.score_floor == 0.0
    else:
        assert all(-1.0 <= v <= 1.0 + 1e-6 for v in scores.values()) and recognizer.score_floor == -1.0


def test_recognizer_factory_and_validation() -> None:
    assert make_recognizer("top5_mean").name == "top5_mean"
    assert make_recognizer("prototype").name == "prototype"
    with pytest.raises(ValueError, match="unknown recognizer"):
        make_recognizer("magic")
    with pytest.raises(ValueError, match="align"):
        NearestNeighbourRecognizer().fit([(1.0, 0.0)], ["a", "b"])
    with pytest.raises(ValueError, match="positive"):
        TopKMeanRecognizer(0)


def test_embedding_cache_round_trip(tmp_path: Path) -> None:
    _, embeddings = _world()
    save_embeddings(tmp_path, embeddings)
    loaded = load_embeddings(tmp_path, embeddings.model_id)
    assert loaded.image_ids == embeddings.image_ids and loaded.seconds_per_image == pytest.approx(0.001)
    assert loaded.vectors[0] == pytest.approx(embeddings.vectors[0], abs=1e-6)
    assert list_embedding_model_ids(tmp_path) == ["fake:test"]
    assert list_embedding_model_ids(tmp_path / "missing") == []


def test_benchmark_selects_on_calib_only_and_final_reports_test_with_intervals() -> None:
    records, embeddings = _world()
    names = ["nearest_neighbour", "prototype", "top3_mean", "linear_probe"]
    factory = make_recognizer
    selection = run_benchmark(records, {"fake:test": embeddings}, factory, names, IDENTITIES, SITES)
    assert selection["phase"] == "select" and "test" not in next(iter(selection["candidates"].values()))
    assert len(selection["candidates"]) == len(names) * 4
    for entry in selection["candidates"].values():
        assert entry["val"]["n"] == 18 and entry["calib"]["n_known"] == 18
        assert (
            entry["calib"]["false_rejection_rate"] <= 0.12
        )  # 5% target on 18 images, two thresholds at most
        assert entry["calib"]["near_ood"]["n"] == 8 and entry["calib"]["far_ood"]["n"] == 8
    chosen = selection["selection"]["selected"]
    assert chosen in selection["candidates"]
    encoder, recognizer, rule = (part.strip() for part in chosen.split("|"))
    final = run_benchmark(
        records,
        {"fake:test": embeddings},
        factory,
        names,
        IDENTITIES,
        SITES,
        final=True,
        access=synthetic_grant(),
        final_candidates=[
            Candidate(encoder, recognizer, ScoreRule(rule)),
            Candidate("fake:test", "nearest_neighbour", ScoreRule.SIMILARITY_AND_MARGIN),
        ],
    )
    assert set(final["candidates"]) == {chosen, "fake:test | nearest_neighbour | similarity_and_margin"}
    test_block = final["candidates"][chosen]["test"]
    assert test_block["n_known"] == 24 and test_block["ambiguous"]["n"] == 4
    assert (
        test_block["far_ood"]["false_acceptance_rate"]
        <= test_block["near_ood"]["false_acceptance_rate"] + 1e-9
    )
    assert set(test_block["intervals_95"]) == {
        "false_rejection_rate",
        "near_false_acceptance_rate",
        "far_false_acceptance_rate",
        "accuracy_all_known",
    }
    assert test_block["risk_coverage"] and test_block["reliability"]["bins"]


class _SpyRecognizer:
    """Records every vector it is asked to score; delegates to the nearest-neighbour recognizer."""

    name = "spy"
    score_floor = -1.0

    def __init__(self) -> None:
        self.inner = NearestNeighbourRecognizer()
        self.scored: list[tuple[float, ...]] = []

    def fit(self, vectors: Sequence[Sequence[float]], landmark_ids: Sequence[str]) -> None:
        self.inner.fit(vectors, landmark_ids)

    def scores(self, vector: Sequence[float]) -> dict[str, float]:
        self.scored.append(tuple(vector))
        return self.inner.scores(vector)


def test_selection_never_scores_test_or_holdout_images_and_only_the_final_phase_scores_test() -> None:
    records, embeddings = _world()
    vectors = embeddings.as_mapping()
    by_split = {
        split: {tuple(vectors[r["image_id"]]) for r in records if r["split"] == split}
        for split in ("gallery", "val", "calib", "test", "holdout")
    }
    spies: list[_SpyRecognizer] = []

    def factory(_name: str) -> _SpyRecognizer:
        spy = _SpyRecognizer()
        spies.append(spy)
        return spy

    selection = run_benchmark(records, {"fake:test": embeddings}, factory, ["spy"], IDENTITIES, SITES)
    scored = {vector for spy in spies for vector in spy.scored}
    assert scored == by_split["val"] | by_split["calib"]
    assert not scored & (by_split["test"] | by_split["holdout"] | by_split["gallery"])
    assert selection["scored_splits"] == ["val", "calib"]
    assert "test" not in next(iter(selection["candidates"].values()))
    spies.clear()
    final = run_benchmark(
        records,
        {"fake:test": embeddings},
        factory,
        ["spy"],
        IDENTITIES,
        SITES,
        final=True,
        final_candidates=[Candidate("fake:test", "spy", ScoreRule.MAX_SCORE)],
        access=synthetic_grant(),
    )
    scored = {vector for spy in spies for vector in spy.scored}
    assert by_split["test"] <= scored and not scored & by_split["holdout"]
    assert final["scored_splits"] == ["val", "calib", "test"]
    with pytest.raises(SplitAccessError, match="frozen test split"):  # no grant, no test scores
        run_benchmark(
            records,
            {"fake:test": embeddings},
            factory,
            ["spy"],
            IDENTITIES,
            SITES,
            final=True,
            final_candidates=[Candidate("fake:test", "spy", ScoreRule.MAX_SCORE)],
        )
    with pytest.raises(SplitAccessError, match="holdout"):  # a grant never opens the holdout
        require_access([Split.HOLDOUT], synthetic_grant())
    for forbidden in (Split.HOLDOUT, Split.UNASSIGNED, Split.GALLERY):
        with pytest.raises(ValueError, match="never scored"):
            fit_and_score(
                records,
                embeddings,
                NearestNeighbourRecognizer(),
                splits=(forbidden,),
                access=synthetic_grant(),
            )


def test_fit_policy_uses_calib_known_images_only_and_select_rule_is_deterministic() -> None:
    records, embeddings = _world()
    recognizer = NearestNeighbourRecognizer()
    scored, timing = fit_and_score(records, embeddings, recognizer)
    assert {s.split for s in scored} == {Split.VAL, Split.CALIB}  # test and holdout are not scored by default
    policy = fit_policy(scored, ScoreRule.MAX_SCORE, recognizer.score_floor, frr_target=0.05)
    known_calib = [s for s in scored if s.split is Split.CALIB and s.status.value == "primary"]
    assert sum(1 for s in known_calib if max(s.identity_scores.values()) < policy.threshold) <= 1
    assert "fit_seconds" in timing
    fake = {
        "x | a | max_score": {
            "recognizer": "a",
            "rule": "max_score",
            "timing": {},
            "val": {"macro_f1": 0.9},
            "calib": {"near_ood": {"false_acceptance_rate": 0.3}, "far_ood": {"false_acceptance_rate": 0.0}},
        },
        "x | b | margin": {
            "recognizer": "b",
            "rule": "margin",
            "timing": {},
            "val": {"macro_f1": 0.89},
            "calib": {"near_ood": {"false_acceptance_rate": 0.1}, "far_ood": {"false_acceptance_rate": 0.0}},
        },
        "x | c | margin": {
            "recognizer": "c",
            "rule": "margin",
            "timing": {},
            "val": {"macro_f1": 0.5},
            "calib": {"near_ood": {"false_acceptance_rate": 0.0}, "far_ood": {"false_acceptance_rate": 0.0}},
        },
    }
    chosen = select_candidate(fake)
    assert chosen["selected"] == "x | b | margin" and "x | c | margin" not in chosen["eligible"]
    assert select_candidate({})["selected"] is None


def test_embed_records_reuses_known_vectors_and_encodes_only_new_images() -> None:
    class CountingEncoder:
        model_id = "fake:counting"
        calls = 0

        def encode(self, images: Any) -> list[tuple[float, ...]]:
            self.calls += len(images)
            return [(1.0, 0.0) for _ in images]

    class Sink:
        def exists(self, image_id: str) -> bool:
            return image_id != "img_missing"

        def load(self, image_id: str) -> Any:
            return image_id

        def save(self, decoded: Any) -> Any:
            raise NotImplementedError

    records: list[dict[str, Any]] = [
        {"record_stage": "admitted", "image_id": "img_a"},
        {"record_stage": "admitted", "image_id": "img_b"},
        {"record_stage": "admitted", "image_id": "img_missing"},
        {"record_stage": "candidate", "image_id": None},
    ]
    encoder = CountingEncoder()
    result = embed_records(records, Sink(), encoder, known={"img_a": (0.0, 1.0)})
    assert encoder.calls == 1 and result.image_ids == ["img_a", "img_b"]
    assert result.vectors == [(0.0, 1.0), (1.0, 0.0)] and result.missing_files == ["img_missing"]
