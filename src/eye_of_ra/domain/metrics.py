"""Evaluation metrics for recognition and unknown detection (standard library only).

Everything here operates on small lists of scores or labels; group-aware bootstrap intervals resample
photographer groups, not images, because images of one photographer are not independent (protocol §4).
"""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

DEFAULT_BOOTSTRAP_SAMPLES = 1000


def rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def quantile(values: Sequence[float], q: float) -> float:
    """Lower empirical quantile (the value at floor(q * (n - 1)) of the sorted sample)."""
    if not values:
        raise ValueError("cannot take a quantile of no values")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.floor(q * (len(ordered) - 1))))
    return ordered[index]


def auroc(positives: Sequence[float], negatives: Sequence[float]) -> float | None:
    """Probability that a random positive (known) scores above a random negative (unknown); ties count
    one half (Mann-Whitney form). ``None`` when either side is empty."""
    if not positives or not negatives:
        return None
    ordered_negatives = sorted(negatives)
    total = 0.0
    for score in positives:
        below = _bisect_left(ordered_negatives, score)
        equal = _bisect_right(ordered_negatives, score) - below
        total += below + 0.5 * equal
    return total / (len(positives) * len(negatives))


def _bisect_left(values: Sequence[float], target: float) -> int:
    low, high = 0, len(values)
    while low < high:
        middle = (low + high) // 2
        if values[middle] < target:
            low = middle + 1
        else:
            high = middle
    return low


def _bisect_right(values: Sequence[float], target: float) -> int:
    low, high = 0, len(values)
    while low < high:
        middle = (low + high) // 2
        if values[middle] <= target:
            low = middle + 1
        else:
            high = middle
    return low


@dataclass(frozen=True, slots=True)
class ClassReport:
    label: str
    support: int
    predicted: int
    true_positives: int

    @property
    def precision(self) -> float | None:
        return rate(self.true_positives, self.predicted)

    @property
    def recall(self) -> float | None:
        return rate(self.true_positives, self.support)

    @property
    def f1(self) -> float | None:
        precision, recall = self.precision, self.recall
        if precision is None or recall is None or precision + recall == 0:
            return None if precision is None or recall is None else 0.0
        return 2 * precision * recall / (precision + recall)


def classification_report(
    truths: Sequence[str], predictions: Sequence[str | None], labels: Sequence[str]
) -> tuple[dict[str, ClassReport], float | None, float | None]:
    """Per-class precision/recall/F1 over the given labels, macro-F1 and accuracy. An abstention
    (``None`` prediction) counts as a miss for its true class and is predicted as nothing."""
    if len(truths) != len(predictions):
        raise ValueError("truths and predictions must align")
    reports: dict[str, ClassReport] = {}
    for label in labels:
        support = sum(1 for truth in truths if truth == label)
        predicted = sum(1 for prediction in predictions if prediction == label)
        true_positives = sum(1 for t, p in zip(truths, predictions, strict=True) if t == p == label)
        reports[label] = ClassReport(label, support, predicted, true_positives)
    f1s = [report.f1 for report in reports.values() if report.support]
    macro_f1 = sum(f for f in f1s if f is not None) / len(f1s) if f1s else None
    accuracy = rate(sum(1 for t, p in zip(truths, predictions, strict=True) if t == p), len(truths))
    return reports, macro_f1, accuracy


def confusion_matrix(truths: Sequence[str], predictions: Sequence[str | None]) -> dict[str, dict[str, int]]:
    matrix: dict[str, Counter[str]] = defaultdict(Counter)
    for truth, prediction in zip(truths, predictions, strict=True):
        matrix[truth][prediction or "abstained"] += 1
    return {truth: dict(row) for truth, row in sorted(matrix.items())}


@dataclass(frozen=True, slots=True)
class RiskCoveragePoint:
    threshold: float
    coverage: float
    risk: float
    accepted_known: int
    accepted_unknown: int


def risk_coverage_curve(
    known: Sequence[tuple[float, bool]], unknown: Sequence[float], max_points: int = 40
) -> list[RiskCoveragePoint]:
    """Selective-prediction curve: for decreasing thresholds, coverage = accepted / all images and risk =
    (accepted wrong knowns + accepted unknowns) / accepted. ``known`` holds (score, correct) pairs."""
    total = len(known) + len(unknown)
    if total == 0:
        return []
    scores = sorted({score for score, _ in known} | set(unknown), reverse=True)
    step = max(1, math.ceil(len(scores) / max_points))
    points: list[RiskCoveragePoint] = []
    for threshold in scores[::step] + ([scores[-1]] if scores[-1] not in scores[::step] else []):
        accepted_known = [correct for score, correct in known if score >= threshold]
        accepted_unknown = sum(1 for score in unknown if score >= threshold)
        accepted = len(accepted_known) + accepted_unknown
        wrong = sum(1 for correct in accepted_known if not correct) + accepted_unknown
        points.append(
            RiskCoveragePoint(
                threshold,
                accepted / total,
                wrong / accepted if accepted else 0.0,
                len(accepted_known),
                accepted_unknown,
            )
        )
    return points


def group_bootstrap_interval(
    items: Sequence[tuple[str, object]],
    statistic: Callable[[Sequence[object]], float | None],
    seed: int,
    samples: int = DEFAULT_BOOTSTRAP_SAMPLES,
    confidence: float = 0.95,
) -> tuple[float, float] | None:
    """Percentile bootstrap interval that resamples photographer groups with replacement. ``items`` are
    (group_id, payload) pairs; ``statistic`` maps a list of payloads to a number (``None`` skips a draw)."""
    by_group: dict[str, list[object]] = defaultdict(list)
    for group_id, payload in items:
        by_group[group_id].append(payload)
    groups = sorted(by_group)
    if len(groups) < 2:  # noqa: PLR2004 - one group cannot be resampled meaningfully
        return None
    rng = random.Random(seed)  # noqa: S311 - reproducible resampling, not a security context
    values: list[float] = []
    for _ in range(samples):
        drawn = [rng.choice(groups) for _ in groups]
        value = statistic([payload for group in drawn for payload in by_group[group]])
        if value is not None:
            values.append(value)
    if not values:
        return None
    tail = (1.0 - confidence) / 2
    return quantile(values, tail), quantile(values, 1.0 - tail)


@dataclass(frozen=True, slots=True)
class ReliabilityBin:
    lower: float
    upper: float
    count: int
    mean_confidence: float | None
    accuracy: float | None


def reliability(
    confidences: Sequence[float], corrects: Sequence[bool], bins: int = 10
) -> tuple[list[ReliabilityBin], float | None]:
    """Reliability bins over [0, 1] and the expected calibration error (count-weighted |acc - conf|)."""
    if len(confidences) != len(corrects):
        raise ValueError("confidences and corrects must align")
    buckets: list[list[tuple[float, bool]]] = [[] for _ in range(bins)]
    for confidence, correct in zip(confidences, corrects, strict=True):
        index = min(bins - 1, max(0, int(confidence * bins)))
        buckets[index].append((confidence, correct))
    result: list[ReliabilityBin] = []
    ece = 0.0
    for index, bucket in enumerate(buckets):
        lower, upper = index / bins, (index + 1) / bins
        if not bucket:
            result.append(ReliabilityBin(lower, upper, 0, None, None))
            continue
        mean_confidence = sum(c for c, _ in bucket) / len(bucket)
        accuracy = sum(1 for _, ok in bucket if ok) / len(bucket)
        ece += len(bucket) / len(confidences) * abs(accuracy - mean_confidence)
        result.append(ReliabilityBin(lower, upper, len(bucket), mean_confidence, accuracy))
    return result, (ece if confidences else None)


def summarize(mapping: Mapping[str, float | None], digits: int = 4) -> dict[str, float | None]:
    return {key: (round(value, digits) if value is not None else None) for key, value in mapping.items()}


def crossed_bootstrap_ratio(
    cells: Mapping[str, Mapping[str, tuple[float, float]]],
    seed: int,
    samples: int = DEFAULT_BOOTSTRAP_SAMPLES,
    confidence: float = 0.95,
) -> tuple[float, float] | None:
    """Percentile interval of a ratio of sums when two things vary at once: the photographer groups the
    images come from (rows) and the questions asked about them (columns). ``cells[group][question]`` is the
    (numerator, denominator) contribution of that pair. Each draw resamples the groups with replacement and,
    independently, the questions with replacement; a pair counts as often as its group times its question
    were drawn. Resampling the groups alone would treat a fixed question set as the whole population."""
    groups = sorted(cells)
    columns = sorted({column for row in cells.values() for column in row})
    if len(groups) < 2 or len(columns) < 2:  # noqa: PLR2004 - one unit cannot be resampled meaningfully
        return None
    rng = random.Random(seed)  # noqa: S311 - reproducible resampling, not a security context
    values: list[float] = []
    for _ in range(samples):
        group_weight = Counter(rng.choice(groups) for _ in groups)
        column_weight = Counter(rng.choice(columns) for _ in columns)
        numerator = denominator = 0.0
        for group, weight in group_weight.items():
            for column, (top, bottom) in cells[group].items():
                factor = weight * column_weight.get(column, 0)
                if factor:
                    numerator += factor * top
                    denominator += factor * bottom
        if denominator:
            values.append(numerator / denominator)
    if not values:
        return None
    tail = (1.0 - confidence) / 2
    return quantile(values, tail), quantile(values, 1.0 - tail)


def matched_threshold(known_scores: Sequence[float], max_rejection_rate: float) -> float | None:
    """The highest threshold that rejects at most ``max_rejection_rate`` of ``known_scores`` (a score is
    accepted when it is at or above the threshold). ``None`` without scores."""
    if not known_scores:
        return None
    ordered = sorted(known_scores)
    allowed = min(len(ordered) - 1, math.floor(max_rejection_rate * len(ordered) + 1e-9))
    return ordered[allowed]
