"""D-Q33: calibration and serving decide with the same rule, and a score exactly at a threshold is accepted.

Observed at the Milestone 10 closeout on the calibration split (reports/milestone_10_api_demo.md §13): the
thresholds are lower empirical quantiles, so each equals the score of one calibration image; the running
service encodes a photograph alone, calibration encodes in batches of 16, and the two embeddings differ by
up to 3.6e-7 per component. The image that defines a threshold is therefore accepted at calibration and can
be rejected when served. These tests pin what is NOT the cause: the decision code and its comparisons are one
function used by both paths. All scores here are SYNTHETIC.
"""

from __future__ import annotations

from eye_of_ra.application.benchmark import ScoredImage, abstention_metrics, fit_policy
from eye_of_ra.domain.recognition import Identified, Unknown, UnknownReason
from eye_of_ra.domain.records import LabelStatus, Split
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule

LABELS = ("lm_a", "lm_b")
THRESHOLD = 0.6860378980636597
MIN_MARGIN = 0.11121273040771484
OBSERVED = 1.1920928955078125e-07
"""How far below the similarity threshold the threshold-defining calibration image scored when served."""


def _known(name: str, top: float, second: float) -> ScoredImage:
    scores = {"lm_a": top, "lm_b": second}
    return ScoredImage(name, f"g_{name}", Split.CALIB, LabelStatus.PRIMARY, "lm_a", "site", None, scores)


def test_a_fitted_threshold_is_the_score_of_one_calibration_image_and_that_image_is_accepted() -> None:
    # twenty known images: similarity 0.70 to 0.89, lead over the runner-up 0.200 to 0.485
    scored = [_known(f"k{index:02d}", 0.70 + index / 100, 0.50 - index / 200) for index in range(20)]
    policy = fit_policy(scored, ScoreRule.SIMILARITY_AND_MARGIN, score_floor=-1.0, frr_target=0.05)
    tops = sorted(image.identity_scores["lm_a"] for image in scored)
    margins = sorted(image.identity_scores["lm_a"] - image.identity_scores["lm_b"] for image in scored)
    assert policy.threshold == tops[0] and policy.min_margin == margins[0]  # floor(0.05 * 19) = 0
    defining = min(scored, key=lambda image: image.identity_scores["lm_a"])
    assert isinstance(policy.decide(defining.identity_scores, {}), Identified)  # the rule the service uses
    report = abstention_metrics(scored, Split.CALIB, policy, LABELS)  # the calibration report
    assert report["false_rejections"] == 0 and report["n_known"] == len(scored)


def test_the_observed_difference_below_a_threshold_is_a_rejection_with_its_reason() -> None:
    policy = RecognitionPolicy(ScoreRule.SIMILARITY_AND_MARGIN, threshold=THRESHOLD, min_margin=MIN_MARGIN)
    assert isinstance(policy.decide({"lm_a": THRESHOLD, "lm_b": 0.5}, {}), Identified)
    rejected = policy.decide({"lm_a": THRESHOLD - OBSERVED, "lm_b": 0.5}, {})
    assert isinstance(rejected, Unknown) and rejected.reason is UnknownReason.LOW_SIMILARITY
    top = 0.8329266309738159
    assert isinstance(policy.decide({"lm_a": top, "lm_b": top - MIN_MARGIN}, {}), Identified)
    short = policy.decide({"lm_a": top, "lm_b": top - MIN_MARGIN + 5e-7}, {})
    assert isinstance(short, Unknown) and short.reason is UnknownReason.LOW_MARGIN


def test_the_report_and_the_rule_agree_on_every_image_near_the_thresholds() -> None:
    """Calibration counts rejections with ``RecognitionPolicy.decide``, the function ``/v1/identify``
    calls: for scores at, just below and just above both thresholds they agree image by image."""
    # values that are exact in binary, so the arithmetic of the margin adds no error of its own
    policy = RecognitionPolicy(ScoreRule.SIMILARITY_AND_MARGIN, threshold=0.75, min_margin=0.25)
    cases = [
        (0.75, 0.5),
        (0.75 - OBSERVED, 0.5 - OBSERVED),
        (0.75 + OBSERVED, 0.5),
        (0.875, 0.625),
        (0.875, 0.625 + 5e-7),
        (0.875, 0.625 - 5e-7),
    ]
    images = [_known(f"n{index}", top, second) for index, (top, second) in enumerate(cases)]
    served = [isinstance(policy.decide(image.identity_scores, {}), Identified) for image in images]
    report = abstention_metrics(images, Split.CALIB, policy, LABELS)
    assert report["false_rejections"] == served.count(False) == 2
    assert report["accepted_known"] == served.count(True) == 4
