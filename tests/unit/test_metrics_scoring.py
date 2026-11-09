"""Metrics, agreement and the generalised scoring policy on hand-computed examples."""

from __future__ import annotations

from typing import Any

import pytest

from eye_of_ra.domain.agreement import agreement_report, cohen_kappa
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.metrics import (
    auroc,
    classification_report,
    confusion_matrix,
    group_bootstrap_interval,
    quantile,
    reliability,
    risk_coverage_curve,
)
from eye_of_ra.domain.recognition import AbstentionPolicy, GalleryHit, Identified, Unknown, UnknownReason
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule, unknown_score


def test_auroc_matches_hand_computation_and_handles_ties() -> None:
    assert auroc([0.9, 0.8], [0.1, 0.2]) == 1.0
    assert auroc([0.1], [0.9]) == 0.0
    assert auroc([0.5, 0.7], [0.5, 0.3]) == pytest.approx((0.5 + 1 + 1 + 1) / 4)
    assert auroc([], [0.1]) is None and auroc([0.1], []) is None


def test_quantile_is_the_lower_empirical_quantile() -> None:
    assert quantile([3.0, 1.0, 2.0], 0.0) == 1.0 and quantile([3.0, 1.0, 2.0], 1.0) == 3.0
    assert (
        quantile([1.0, 2.0, 3.0, 4.0, 5.0], 0.05) == 1.0 and quantile([1.0, 2.0, 3.0, 4.0, 5.0], 0.5) == 3.0
    )
    with pytest.raises(ValueError, match="no values"):
        quantile([], 0.5)


def test_classification_report_and_confusion_treat_abstention_as_a_miss() -> None:
    truths = ["a", "a", "b", "b", "c"]
    predictions: list[str | None] = ["a", None, "b", "a", "c"]
    reports, macro_f1, accuracy = classification_report(truths, predictions, ["a", "b", "c"])
    assert reports["a"].precision == 0.5 and reports["a"].recall == 0.5
    assert reports["b"].recall == 0.5 and reports["b"].precision == 1.0
    assert reports["c"].f1 == 1.0
    assert macro_f1 == pytest.approx((0.5 + 2 / 3 + 1.0) / 3)
    assert accuracy == pytest.approx(3 / 5)
    assert confusion_matrix(truths, predictions) == {
        "a": {"a": 1, "abstained": 1},
        "b": {"b": 1, "a": 1},
        "c": {"c": 1},
    }


def test_risk_coverage_curve_coverage_grows_as_threshold_falls() -> None:
    points = risk_coverage_curve([(0.9, True), (0.7, False), (0.6, True)], [0.8, 0.5])
    coverages = [p.coverage for p in points]
    assert coverages == sorted(coverages) and coverages[-1] == 1.0
    assert points[0].risk == 0.0 and points[-1].risk == pytest.approx(3 / 5)
    assert risk_coverage_curve([], []) == []


def test_group_bootstrap_is_deterministic_and_needs_two_groups() -> None:
    items = [("g1", True), ("g1", True), ("g2", False), ("g3", True), ("g3", True)]
    mean = lambda values: sum(1 for v in values if v) / len(values)  # noqa: E731
    first = group_bootstrap_interval(items, mean, seed=1, samples=200)
    second = group_bootstrap_interval(items, mean, seed=1, samples=200)
    assert first == second and first is not None and 0.0 <= first[0] <= first[1] <= 1.0
    assert group_bootstrap_interval([("only", True)], mean, seed=1) is None


def test_reliability_bins_and_expected_calibration_error() -> None:
    bins, ece = reliability([0.95, 0.9, 0.15], [True, False, False], bins=2)
    assert bins[1].count == 2 and bins[1].accuracy == 0.5 and bins[0].count == 1
    assert ece == pytest.approx((2 / 3) * abs(0.5 - 0.925) + (1 / 3) * abs(0.0 - 0.15))
    assert reliability([], [])[1] is None


def test_cohen_kappa_and_agreement_report() -> None:
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
    assert cohen_kappa([], []) is None
    key: list[dict[str, Any]] = [
        {"image_id": "img_1", "landmark_id": "x", "label_status": "primary"},
        {"image_id": "img_2", "landmark_id": "y", "label_status": "primary"},
        {"image_id": "img_3", "landmark_id": None, "label_status": "distractor_near"},
    ]
    answers = {
        "img_1": {"landmark_id": "x", "label_status": "primary"},
        "img_2": {"landmark_id": "x", "label_status": "primary"},
    }
    report = agreement_report(key, answers)
    assert report.items == 2 and report.unanswered == ["img_3"]
    assert report.percent_agreement["landmark_id"] == 0.5 and report.percent_agreement["label_status"] == 1.0
    assert report.disagreements == [{"image_id": "img_2", "landmark_id": {"first": "y", "second": "x"}}]
    assert report.passes is False


def test_unknown_score_rules_and_policy_decisions() -> None:
    scores = {"a": 0.8, "b": 0.6}
    assert unknown_score(scores, ScoreRule.MAX_SCORE, -1.0) == 0.8
    assert unknown_score(scores, ScoreRule.MARGIN, -1.0) == pytest.approx(0.2)
    assert unknown_score(scores, ScoreRule.COMBINED, -1.0) == pytest.approx(1.0)
    assert unknown_score({"a": 0.8}, ScoreRule.MARGIN, -1.0) == pytest.approx(1.8)
    assert unknown_score({}, ScoreRule.MAX_SCORE, 0.0) == 0.0
    sites = {"a": "site_a", "b": "site_b"}
    accept = RecognitionPolicy(ScoreRule.COMBINED, threshold=0.9).decide(scores, sites)
    assert isinstance(accept, Identified) and accept.top.landmark_id == "a" and accept.top.site_id == "site_a"
    assert 0.0 < accept.confidence < 1.0
    reject = RecognitionPolicy(ScoreRule.MARGIN, threshold=0.3).decide(scores, sites)
    assert isinstance(reject, Unknown) and reject.reason is UnknownReason.LOW_MARGIN
    assert isinstance(RecognitionPolicy(ScoreRule.MAX_SCORE, threshold=0.5).decide({}, sites), Unknown)
    with pytest.raises(DomainError):
        RecognitionPolicy(ScoreRule.MAX_SCORE, threshold=0.5, min_margin=0.1)


def test_two_threshold_rule_reproduces_the_milestone_4_policy() -> None:
    hits = [GalleryHit("i1", "a", 0.82), GalleryHit("i2", "b", 0.78), GalleryHit("i3", "a", 0.5)]
    sites = {"a": "s", "b": "t"}
    baseline = AbstentionPolicy(min_similarity=0.7, min_margin=0.1)
    generalised = RecognitionPolicy(ScoreRule.SIMILARITY_AND_MARGIN, threshold=0.7, min_margin=0.1)
    scores = {"a": 0.82, "b": 0.78}
    old, new = baseline.decide(hits, sites), generalised.decide(scores, sites)
    assert (
        isinstance(old, Unknown)
        and isinstance(new, Unknown)
        and old.reason is new.reason is UnknownReason.LOW_MARGIN
    )
    clear = {"a": 0.9, "b": 0.3}
    assert isinstance(generalised.decide(clear, sites), Identified)
    assert isinstance(
        RecognitionPolicy(ScoreRule.SIMILARITY_AND_MARGIN, threshold=0.95, min_margin=0.1).decide(
            clear, sites
        ),
        Unknown,
    )
