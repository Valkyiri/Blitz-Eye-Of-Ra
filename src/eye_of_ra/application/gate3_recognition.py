"""Gate 3, recognition stage: AC-1 to AC-5 for the production policy and the preregistered ablations.

Every variant is scored on the same images. Point estimates reuse the Milestone 5 metric code
(``application/benchmark.py``) so that they can be compared with the earlier reports; the intervals are
percentile bootstraps over photographer groups (``domain.metrics.group_bootstrap_interval``), the unit the
frozen splits were assigned by. Thresholds of the ablation rules are fitted on the calibration split's known
images at the false-rejection target, exactly as the production thresholds were; nothing is fitted on the
evaluated split.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Final, cast

from eye_of_ra.application.benchmark import ScoredImage, abstention_metrics, fit_policy, recognition_metrics
from eye_of_ra.domain.metrics import (
    auroc,
    classification_report,
    group_bootstrap_interval,
    matched_threshold,
    rate,
)
from eye_of_ra.domain.recognition import Identified
from eye_of_ra.domain.records import LabelStatus, Split
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule, ranked_scores, unknown_score

THRESHOLDS_CALIBRATION_FILE: Final = "calibration_file"
THRESHOLDS_CALIB_QUANTILE: Final = "calib_quantile"
THRESHOLDS_NONE: Final = "none"
_DIGITS: Final = 4


@dataclass(frozen=True, slots=True)
class RecognitionVariant:
    """One recognition configuration of the batch. ``rule`` is a score rule, or ``None`` for the closed-set
    reading in which every image is accepted. ``thresholds`` says where the thresholds come from."""

    name: str
    recognizer: str
    rule: str | None
    thresholds: str
    description: str


@dataclass(frozen=True, slots=True)
class Resampling:
    """How intervals are computed: the seed and the number of replicates of the group bootstrap."""

    seed: int
    samples: int


def ratio(count: int, n: int, interval: tuple[float, float] | None = None) -> dict[str, Any]:
    """A proportion with its numerator, denominator and 95 % interval."""
    value = rate(count, n)
    return {
        "count": count,
        "n": n,
        "value": round(value, _DIGITS) if value is not None else None,
        "exact": value,
        "ci95": [round(interval[0], _DIGITS), round(interval[1], _DIGITS)] if interval else None,
    }


def scalar(value: float | None, interval: tuple[float, float] | None = None) -> dict[str, Any]:
    """A statistic with its interval. ``value`` is rounded for display; ``exact`` is what a target is
    compared with, so that a value just short of a target cannot round up to it."""
    return {
        "value": round(value, _DIGITS) if value is not None else None,
        "exact": value,
        "ci95": [round(interval[0], _DIGITS), round(interval[1], _DIGITS)] if interval else None,
    }


def grouped_interval[T](
    items: Sequence[tuple[str, T]], statistic: Callable[[Sequence[T]], float | None], resampling: Resampling
) -> tuple[float, float] | None:
    """The group bootstrap of ``domain.metrics`` with the payload type kept."""
    return group_bootstrap_interval(
        cast("Sequence[tuple[str, object]]", items),
        cast("Callable[[Sequence[object]], float | None]", statistic),
        resampling.seed,
        resampling.samples,
    )


def share(items: Sequence[tuple[str, bool]], resampling: Resampling) -> dict[str, Any]:
    """Proportion of true flags over (group, flag) items with a group-bootstrap interval."""
    interval = grouped_interval(items, _mean_flag, resampling)
    return ratio(sum(1 for _group, flag in items if flag), len(items), interval)


def _mean_flag(values: Sequence[bool]) -> float | None:
    return rate(sum(1 for value in values if value), len(values))


def top_label(image: ScoredImage) -> str | None:
    ranked = ranked_scores(image.identity_scores)
    return ranked[0][0] if ranked else None


def margin(image: ScoredImage, floor: float) -> float:
    return unknown_score(image.identity_scores, ScoreRule.MARGIN, floor)


def policy_for(
    variant: RecognitionVariant,
    scored: Sequence[ScoredImage],
    floor: float,
    production: RecognitionPolicy,
    frr_target: float,
) -> RecognitionPolicy:
    """The policy of a variant: the calibration file's, one fitted on calib known images, or accept-all."""
    if variant.thresholds == THRESHOLDS_CALIBRATION_FILE:
        return production
    if variant.rule is None or variant.thresholds == THRESHOLDS_NONE:
        # Closed set: a threshold below every possible score accepts every image.
        return RecognitionPolicy(rule=ScoreRule.MAX_SCORE, threshold=floor - 1.0, score_floor=floor)
    return fit_policy(scored, ScoreRule(variant.rule), floor, frr_target)


def evaluate_recognition(
    scored: Mapping[str, Sequence[ScoredImage]],
    floors: Mapping[str, float],
    production: RecognitionPolicy,
    variants: Sequence[RecognitionVariant],
    reference: str,
    *,
    split: Split,
    labels: Sequence[str],
    sites: Mapping[str, str],
    resampling: Resampling,
    frr_target: float,
) -> dict[str, Any]:
    """Every variant on ``split``; ``scored[recognizer]`` holds that recognizer's scores of the calibration
    and the evaluated images. ``reference`` names the variant the others are compared with."""
    blocks: dict[str, Any] = {}
    accepted: dict[str, dict[str, bool]] = {}
    correct: dict[str, dict[str, bool]] = {}
    policies: dict[str, RecognitionPolicy] = {}
    for variant in variants:
        images = scored[variant.recognizer]
        floor = floors[variant.recognizer]
        policy = policy_for(variant, images, floor, production, frr_target)
        policies[variant.name] = policy
        own = [image for image in images if image.split is split]
        accepted[variant.name] = {image.image_id: policy.accepts(image.identity_scores) for image in own}
        correct[variant.name] = {
            image.image_id: accepted[variant.name][image.image_id] and top_label(image) == image.truth
            for image in own
        }
        blocks[variant.name] = _variant_block(
            variant, images, policy, floor, split, labels, sites, resampling, frr_target
        )
    reference_images = [
        image for image in scored[_recognizer_of(variants, reference)] if image.split is split
    ]
    for variant in variants:
        if variant.name == reference:
            continue
        blocks[variant.name]["difference_from_reference"] = _differences(
            reference_images, accepted, correct, reference, variant.name, resampling
        )
    return {
        "split": split.value,
        "reference": reference,
        "frr_target": frr_target,
        "site_level": site_level_accuracy(reference_images, policies[reference], labels, sites, resampling),
        "variants": blocks,
        "rows": recognition_rows(
            reference_images, policies[reference], floors[_recognizer_of(variants, reference)], sites
        ),
    }


def _recognizer_of(variants: Sequence[RecognitionVariant], name: str) -> str:
    for variant in variants:
        if variant.name == name:
            return variant.recognizer
    raise ValueError(f"unknown recognition variant {name!r}")


def _variant_block(
    variant: RecognitionVariant,
    images: Sequence[ScoredImage],
    policy: RecognitionPolicy,
    floor: float,
    split: Split,
    labels: Sequence[str],
    sites: Mapping[str, str],
    resampling: Resampling,
    frr_target: float,
) -> dict[str, Any]:
    closed = recognition_metrics(images, split, labels)
    opened = abstention_metrics(images, split, policy, labels, sites)
    own = [image for image in images if image.split is split]
    known = [image for image in own if image.status is LabelStatus.PRIMARY]
    near = [image for image in own if image.status is LabelStatus.DISTRACTOR_NEAR]
    far = [image for image in own if image.status is LabelStatus.DISTRACTOR_FAR]

    def accepts(image: ScoredImage) -> bool:
        return isinstance(policy.decide(image.identity_scores, {}), Identified)

    def score(image: ScoredImage) -> float:
        return unknown_score(image.identity_scores, policy.rule, policy.score_floor)

    def macro_f1(prediction: Callable[[ScoredImage], str | None]) -> dict[str, Any]:
        pairs = [(image.group_id, (str(image.truth), prediction(image))) for image in known]
        value = _macro_f1([pair for _group, pair in pairs], labels)
        interval = grouped_interval(pairs, lambda drawn: _macro_f1(drawn, labels), resampling)
        return scalar(value, interval)

    return {
        "variant": asdict(variant),
        "policy": {
            "rule": policy.rule.value,
            "threshold": policy.threshold,
            "min_margin": policy.min_margin,
            "score_floor": policy.score_floor,
            "accepts_everything": variant.rule is None,
        },
        "counts": {
            "known": len(known),
            "near_ood": len(near),
            "far_ood": len(far),
            "ambiguous": opened["ambiguous"]["n"],
            "known_groups": len({image.group_id for image in known}),
            "near_ood_groups": len({image.group_id for image in near}),
            "far_ood_groups": len({image.group_id for image in far}),
        },
        "closed_set": {
            "top1_accuracy": share([(i.group_id, top_label(i) == i.truth) for i in known], resampling),
            "macro_f1": macro_f1(top_label),
            "confusion": closed["confusion"],
        },
        "open_set": {
            "accuracy_all_known": share(
                [(i.group_id, accepts(i) and top_label(i) == i.truth) for i in known], resampling
            ),
            "accuracy_among_accepted": share(
                [(i.group_id, top_label(i) == i.truth) for i in known if accepts(i)], resampling
            ),
            "macro_f1_with_abstention": macro_f1(lambda i: top_label(i) if accepts(i) else None),
            "false_rejection_rate": share([(i.group_id, not accepts(i)) for i in known], resampling),
            "near_false_acceptance_rate": share([(i.group_id, accepts(i)) for i in near], resampling),
            "far_false_acceptance_rate": share([(i.group_id, accepts(i)) for i in far], resampling),
        },
        "auroc": {
            "near_ood": _auroc(known, near, score, resampling),
            "far_ood": _auroc(known, far, score, resampling),
        },
        "matched_false_rejection": _matched(known, near, far, score, frr_target, resampling),
        "per_landmark": opened["per_landmark"],
        "confusions": opened["confusions"],
        "near_ood_by_category": opened["near_ood"]["by_category"],
        "far_ood_by_category": opened["far_ood"]["by_category"],
        "ambiguous": opened["ambiguous"],
        "risk_coverage": opened["risk_coverage"],
        "reliability": opened["reliability"],
    }


def _macro_f1(pairs: Sequence[tuple[str, str | None]], labels: Sequence[str]) -> float | None:
    truths = [truth for truth, _prediction in pairs]
    predictions = [prediction for _truth, prediction in pairs]
    return classification_report(truths, predictions, labels)[1] if truths else None


def _auroc(
    known: Sequence[ScoredImage],
    unknown: Sequence[ScoredImage],
    score: Callable[[ScoredImage], float],
    resampling: Resampling,
) -> dict[str, Any]:
    """AUROC of the rule score, known against one distractor set; groups of both sets are resampled
    together."""
    items = [(image.group_id, (True, score(image))) for image in known]
    items += [(image.group_id, (False, score(image))) for image in unknown]
    value = auroc([score(image) for image in known], [score(image) for image in unknown])
    interval = grouped_interval(items, _auroc_of, resampling)
    return {**scalar(value, interval), "n_known": len(known), "n_unknown": len(unknown)}


def _auroc_of(drawn: Sequence[tuple[bool, float]]) -> float | None:
    positives = [value for is_known, value in drawn if is_known]
    negatives = [value for is_known, value in drawn if not is_known]
    return auroc(positives, negatives)


def _matched(
    known: Sequence[ScoredImage],
    near: Sequence[ScoredImage],
    far: Sequence[ScoredImage],
    score: Callable[[ScoredImage], float],
    frr_target: float,
    resampling: Resampling,
) -> dict[str, Any]:
    """AC-4 read literally: false acceptance at the threshold that rejects at most ``frr_target`` of the
    evaluated known images. The threshold is set on the evaluated split itself, so this describes how
    separable the scores are, not the behaviour of a deployable policy. It uses the single rule score; for
    the two-threshold rule that is the similarity alone."""
    threshold = matched_threshold([score(image) for image in known], frr_target)
    if threshold is None:
        return {"threshold": None}

    def at_match(drawn: Sequence[tuple[bool, float]]) -> float | None:
        own = [value for is_known, value in drawn if is_known]
        other = [value for is_known, value in drawn if not is_known]
        cut = matched_threshold(own, frr_target)
        if cut is None or not other:
            return None
        return sum(1 for value in other if value >= cut) / len(other)

    def block(items: Sequence[ScoredImage]) -> dict[str, Any]:
        pool = [(image.group_id, (True, score(image))) for image in known]
        pool += [(image.group_id, (False, score(image))) for image in items]
        interval = grouped_interval(pool, at_match, resampling)
        return ratio(sum(1 for image in items if score(image) >= threshold), len(items), interval)

    return {
        "threshold": threshold,
        "known_rejected": ratio(sum(1 for image in known if score(image) < threshold), len(known)),
        "near_false_acceptance_rate": block(near),
        "far_false_acceptance_rate": block(far),
    }


def _differences(
    images: Sequence[ScoredImage],
    accepted: Mapping[str, Mapping[str, bool]],
    correct: Mapping[str, Mapping[str, bool]],
    reference: str,
    other: str,
    resampling: Resampling,
) -> dict[str, Any]:
    """Paired differences (variant minus reference) on the same images, with group-bootstrap intervals."""

    def paired(
        subset: Sequence[ScoredImage], flags: Mapping[str, Mapping[str, bool]], invert: bool = False
    ) -> dict[str, Any]:
        pairs: list[tuple[str, tuple[bool, bool]]] = []
        for image in subset:
            ours, theirs = flags[reference][image.image_id], flags[other][image.image_id]
            pairs.append((image.group_id, (not ours, not theirs) if invert else (ours, theirs)))
        value = _paired_difference([pair for _group, pair in pairs])
        interval = grouped_interval(pairs, _paired_difference, resampling)
        changed = sum(1 for _group, (ours, theirs) in pairs if ours != theirs)
        return {**scalar(value, interval), "n": len(pairs), "images_changed": changed}

    known = [image for image in images if image.status is LabelStatus.PRIMARY]
    near = [image for image in images if image.status is LabelStatus.DISTRACTOR_NEAR]
    far = [image for image in images if image.status is LabelStatus.DISTRACTOR_FAR]
    return {
        "accuracy_all_known": paired(known, correct),
        "false_rejection_rate": paired(known, accepted, invert=True),
        "near_false_acceptance_rate": paired(near, accepted),
        "far_false_acceptance_rate": paired(far, accepted),
    }


def _paired_difference(drawn: Sequence[tuple[bool, bool]]) -> float | None:
    if not drawn:
        return None
    ours = sum(1 for reference, _variant in drawn if reference)
    theirs = sum(1 for _reference, variant in drawn if variant)
    return (theirs - ours) / len(drawn)


def site_level_accuracy(
    images: Sequence[ScoredImage],
    policy: RecognitionPolicy,
    labels: Sequence[str],
    sites: Mapping[str, str],
    resampling: Resampling,
) -> dict[str, Any]:
    """AC-2: top-1 accuracy at the physical-site level, on known images of sites that hold at least two of
    the evaluated identities. With one identity per site the site follows from the monument and the
    criterion has nothing to measure; it is then reported as not applicable."""
    by_site: dict[str, list[str]] = {}
    for label in labels:
        by_site.setdefault(sites.get(label, ""), []).append(label)
    eligible = {site for site, members in by_site.items() if site and len(members) > 1}
    if not eligible:
        return {
            "applicable": False,
            "reason": (
                "no physical site holds two of the evaluated identities: "
                + ", ".join(f"{site}: {len(members)}" for site, members in sorted(by_site.items()))
            ),
            "identities_per_site": {site: sorted(members) for site, members in sorted(by_site.items())},
        }
    items = [
        (
            image.group_id,
            policy.accepts(image.identity_scores) and sites.get(str(top_label(image))) == image.site_id,
        )
        for image in images
        if image.status is LabelStatus.PRIMARY and image.site_id in eligible
    ]
    return {"applicable": True, "sites": sorted(eligible), "site_top1_accuracy": share(items, resampling)}


def recognition_rows(
    images: Sequence[ScoredImage], policy: RecognitionPolicy, floor: float, sites: Mapping[str, str]
) -> list[dict[str, Any]]:
    """One row per evaluated image under the reference policy: what the error taxonomy and the plots read."""
    rows: list[dict[str, Any]] = []
    for image in images:
        ranked = ranked_scores(image.identity_scores)
        predicted = ranked[0][0] if ranked else None
        rule_score = unknown_score(image.identity_scores, policy.rule, policy.score_floor)
        rows.append(
            {
                "image_id": image.image_id,
                "group_id": image.group_id,
                "label_status": image.status.value,
                "truth": image.truth,
                "site_id": image.site_id,
                "distractor_category": image.distractor_category,
                "predicted": predicted,
                "predicted_site": sites.get(predicted or ""),
                "accepted": policy.accepts(image.identity_scores),
                "similarity": round(ranked[0][1], 6) if ranked else None,
                "margin": round(margin(image, floor), 6),
                "confidence": round(policy.confidence_for(rule_score), 6),
            }
        )
    return rows
