"""Use case: evaluate visual evidence retrieval and multimodal fusion (AC-6, Milestone 7 brief §5).

Examples are admitted images of development splits (``val``, ``calib``; the frozen ``test`` split and the
reserved ``holdout`` are refused) with their cached embeddings, so each pipeline policy is driven through
``answer_embedding`` without decoding images. For every policy the use case records, with exact denominators:

- visual Recall@k / Recall@1 of the raw gallery hits against the true identity (independent of the decision);
- recognition outcomes (identified correct / wrong / unknown) — identical across policies by construction;
- supporting-evidence statistics: count, distinct photographers, single-photographer packs, near-duplicate
  pairs inside the pack, flags raised;
- abstention preservation on distractors (an ``Unknown`` decision must yield an empty pack);
- text behaviour under the predicted identity on the question set: gold-passage recall, cross-landmark
  contamination, quoted passages that name another landmark, unsupported citations, verification issues.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import mean
from typing import Any, Final

from eye_of_ra.application.pipeline import PipelineResult, SlicePipeline
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.metrics import group_bootstrap_interval, rate
from eye_of_ra.domain.queries import PARTIAL_SUPPORT
from eye_of_ra.domain.recognition import Identified, Unknown
from eye_of_ra.domain.records import LabelStatus, RecordStage, Split
from eye_of_ra.domain.retrieval_metrics import EXPECT_ANSWER, EvalQuestion
from eye_of_ra.domain.visual_evidence import (
    NEAR_DUPLICATE_HAMMING,
    NEAR_DUPLICATE_SIMILARITY,
    hamming_distance,
)

ALLOWED_SPLITS: Final = frozenset({Split.VAL, Split.CALIB})
BOOTSTRAP_SEED: Final = 20261109


@dataclass(frozen=True, slots=True)
class FusionExample:
    image_id: str
    split: str
    label_status: str
    landmark_id: str | None
    site_id: str | None
    source_group_id: str
    vector: tuple[float, ...]

    @property
    def is_known(self) -> bool:
        return self.label_status == LabelStatus.PRIMARY.value and self.landmark_id is not None


def examples_from_records(
    records: Sequence[Mapping[str, Any]],
    embeddings: Mapping[str, Sequence[float]],
    splits: Sequence[Split],
    landmark_ids: Sequence[str],
) -> list[FusionExample]:
    """Admitted images of the requested development splits that have a cached embedding. Known images are
    restricted to the slice landmarks; distractors and ambiguous images are kept whatever their labels."""
    forbidden = set(splits) - ALLOWED_SPLITS
    if forbidden:
        names = ", ".join(sorted(split.value for split in forbidden))
        raise ValueError(f"split(s) {names} may not be used for fusion development (frozen test / holdout)")
    wanted = {split.value for split in splits}
    allowed_landmarks = set(landmark_ids)
    examples: list[FusionExample] = []
    for record in records:
        if record.get("record_stage") != RecordStage.ADMITTED.value or record.get("split") not in wanted:
            continue
        image_id = str(record["image_id"])
        vector = embeddings.get(image_id)
        if vector is None:
            continue
        status = str(record.get("label_status"))
        landmark_id = record.get("landmark_id")
        if status == LabelStatus.PRIMARY.value and landmark_id not in allowed_landmarks:
            continue
        examples.append(
            FusionExample(
                image_id=image_id,
                split=str(record["split"]),
                label_status=status,
                landmark_id=str(landmark_id) if landmark_id else None,
                site_id=str(record["site_id"]) if record.get("site_id") else None,
                source_group_id=str(record.get("source_group_id") or image_id),
                vector=tuple(float(v) for v in vector),
            )
        )
    return examples


def near_duplicate_pairs(
    image_ids: Sequence[str],
    gallery_vectors: Mapping[str, Sequence[float]],
    gallery_phash: Mapping[str, str | None],
    *,
    similarity: float = NEAR_DUPLICATE_SIMILARITY,
    hamming: int = NEAR_DUPLICATE_HAMMING,
) -> int:
    """Pairs inside one evidence set that the near-duplicate rule would call the same photograph."""
    count = 0
    for index, left in enumerate(image_ids):
        for right in image_ids[index + 1 :]:
            left_hash, right_hash = gallery_phash.get(left), gallery_phash.get(right)
            distance = hamming_distance(left_hash, right_hash) if left_hash and right_hash else None
            if distance is not None and distance <= hamming:
                count += 1
                continue
            left_vector, right_vector = gallery_vectors.get(left), gallery_vectors.get(right)
            if (
                left_vector is not None
                and right_vector is not None
                and _cosine(left_vector, right_vector) >= similarity
            ):
                count += 1
    return count


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norms = (sum(a * a for a in left) ** 0.5) * (sum(b * b for b in right) ** 0.5)
    return dot / norms if norms else 0.0


def evaluate_fusion(
    pipelines: Mapping[str, SlicePipeline],
    examples: Sequence[FusionExample],
    questions: Sequence[EvalQuestion],
    *,
    gallery_vectors: Mapping[str, Sequence[float]],
    gallery_phash: Mapping[str, str | None],
    aliases: AliasTable | None,
    k: int = 5,
    max_questions_per_image: int = 3,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    questions_by_landmark: dict[str, list[EvalQuestion]] = {}
    for question in questions:
        if question.expected == EXPECT_ANSWER and question.landmark_id is not None:
            questions_by_landmark.setdefault(question.landmark_id, []).append(question)
    decisions: dict[str, dict[str, str]] = {}
    report: dict[str, Any] = {"k": k, "policies": {}, "examples": _example_counts(examples)}
    for name, pipeline in pipelines.items():
        summary, seen = _evaluate_policy(
            pipeline, examples, questions_by_landmark, gallery_vectors, gallery_phash, aliases, k,
            max_questions_per_image, seed,
        )  # fmt: skip
        report["policies"][name] = summary
        decisions[name] = seen
    names = list(pipelines)
    if len(names) > 1:
        base = decisions[names[0]]
        report["decision_agreement"] = {
            other: {
                "compared": len(base),
                "differences": sum(
                    1 for image_id, label in base.items() if decisions[other].get(image_id) != label
                ),
            }
            for other in names[1:]
        }
    return report


def _example_counts(examples: Sequence[FusionExample]) -> dict[str, Any]:
    return {
        "total": len(examples),
        "by_split": dict(Counter(example.split for example in examples)),
        "by_label_status": dict(Counter(example.label_status for example in examples)),
        "known_by_landmark": dict(Counter(e.landmark_id for e in examples if e.is_known and e.landmark_id)),
        "source_groups": len({example.source_group_id for example in examples}),
    }


def _evaluate_policy(
    pipeline: SlicePipeline,
    examples: Sequence[FusionExample],
    questions_by_landmark: Mapping[str, Sequence[EvalQuestion]],
    gallery_vectors: Mapping[str, Sequence[float]],
    gallery_phash: Mapping[str, str | None],
    aliases: AliasTable | None,
    k: int,
    max_questions: int,
    seed: int,
) -> tuple[dict[str, Any], dict[str, str]]:
    recall_items: list[tuple[str, object]] = []
    recall_1: list[float] = []
    per_landmark: dict[str, dict[str, int]] = {}
    outcomes: Counter[str] = Counter()
    flags: Counter[str] = Counter()
    evidence_counts: list[int] = []
    distinct_groups: list[int] = []
    duplicate_pairs = 0
    single_group_packs = 0
    wrong_identity_packs = 0
    distractor: dict[str, Counter[str]] = {}
    seen: dict[str, str] = {}
    text_items: list[tuple[str, object]] = []
    text_stats: Counter[str] = Counter()
    for example in examples:
        result = pipeline.answer_embedding(example.vector, None)
        seen[example.image_id] = _decision_label(result)
        flags.update(result.pack.coverage_flags)
        if example.is_known and example.landmark_id is not None:
            truth = example.landmark_id
            hit_landmarks = [hit.landmark_id for hit in result.hits[:k]]
            hit = 1.0 if truth in hit_landmarks else 0.0
            recall_items.append((example.source_group_id, hit))
            recall_1.append(1.0 if hit_landmarks[:1] == [truth] else 0.0)
            landmark_row = per_landmark.setdefault(
                truth, {"n": 0, "hits": 0, "identified_correct": 0, "identified_wrong": 0, "unknown": 0}
            )
            landmark_row["n"] += 1
            landmark_row["hits"] += int(hit)
            if isinstance(result.decision, Identified):
                correct = result.decision.top.landmark_id == truth
                outcomes["identified_correct" if correct else "identified_wrong"] += 1
                landmark_row["identified_correct" if correct else "identified_wrong"] += 1
                ids = [item.image_id for item in result.pack.visual]
                evidence_counts.append(len(ids))
                groups = {item.source_group_id for item in result.pack.visual}
                distinct_groups.append(len(groups))
                single_group_packs += int(len(groups) == 1 and bool(ids))
                duplicate_pairs += near_duplicate_pairs(ids, gallery_vectors, gallery_phash)
                wrong_identity_packs += int(any(item.landmark_id != truth for item in result.pack.visual))
                if correct:
                    _run_questions(
                        pipeline, example, questions_by_landmark.get(truth, ())[:max_questions], aliases,
                        text_items, text_stats,
                    )  # fmt: skip
            else:
                outcomes["unknown"] += 1
                landmark_row["unknown"] += 1
        else:
            bucket = distractor.setdefault(example.label_status, Counter())
            bucket["n"] += 1
            if isinstance(result.decision, Unknown):
                bucket["abstained"] += 1
                bucket["abstained_with_empty_pack"] += int(not result.pack.visual and not result.pack.text)
                bucket["site_hints"] += int(result.pack.site_hint is not None)
            else:
                bucket["false_accepts"] += 1
    recall_values = [float(hit) for _, hit in recall_items]  # type: ignore[arg-type]
    known_n = len(recall_values)
    summary: dict[str, Any] = {
        "fusion_policy": pipeline.fusion_policy.value,
        "known": {
            "n": known_n,
            f"visual_recall@{k}": {
                "mean": round(mean(recall_values), 4) if recall_values else None,
                "ci95": _interval(recall_items, seed),
                "hits": int(sum(recall_values)),
            },
            "visual_recall@1": round(mean(recall_1), 4) if recall_1 else None,
            "identified_correct": outcomes["identified_correct"],
            "identified_wrong": outcomes["identified_wrong"],
            "unknown": outcomes["unknown"],
            "per_landmark": {
                landmark: {**row, f"visual_recall@{k}": rate(row["hits"], row["n"])}
                for landmark, row in sorted(per_landmark.items())
            },
        },
        "evidence": {
            "packs": len(evidence_counts),
            "mean_images": round(mean(evidence_counts), 3) if evidence_counts else None,
            "mean_distinct_photographers": round(mean(distinct_groups), 3) if distinct_groups else None,
            "single_photographer_packs": single_group_packs,
            "near_duplicate_pairs_inside_packs": duplicate_pairs,
            "packs_with_wrong_identity_images": wrong_identity_packs,
        },
        "distractors": {status: dict(counter) for status, counter in sorted(distractor.items())},
        "flags": dict(sorted(flags.items())),
        "questions": _text_summary(text_items, text_stats, seed),
    }
    return summary, seen


def _run_questions(
    pipeline: SlicePipeline,
    example: FusionExample,
    questions: Sequence[EvalQuestion],
    aliases: AliasTable | None,
    text_items: list[tuple[str, object]],
    text_stats: Counter[str],
) -> None:
    truth = example.landmark_id or ""
    for question in questions:
        result = pipeline.answer_embedding(example.vector, question.question)
        text_stats["runs"] += 1
        returned = [item.chunk_id for item in result.pack.text]
        text_items.append(
            (example.source_group_id, 1.0 if set(returned) & set(question.gold_chunk_ids) else 0.0)
        )
        text_stats["passages_returned"] += len(returned)
        text_stats["passages_other_landmark"] += sum(
            1 for item in result.pack.text if item.landmark_id != truth
        )
        quoted = {
            label: evidence for label, evidence in result.answer.labels.items() if label.startswith("T")
        }
        text_stats["quoted_passages"] += len(quoted)
        by_id = {item.chunk_id: item for item in result.pack.text}
        asked = aliases.detect(question.question) if aliases is not None else frozenset()
        for chunk_id in quoted.values():
            passage = by_id.get(chunk_id)
            if passage is None:
                text_stats["unsupported_citations"] += 1
                continue
            if passage.support is not None and passage.support < PARTIAL_SUPPORT:
                text_stats["unsupported_citations"] += 1
            if aliases is not None and (aliases.detect(passage.text) - {truth} - set(asked)):
                text_stats["quoted_passages_naming_other_landmark"] += 1
        text_stats["verification_issues"] += len(result.verification)
        text_stats["abstained_answers"] += int(result.answer.abstained)
        text_stats["low_support_flags"] += int("low_support" in result.pack.coverage_flags)


def _text_summary(items: Sequence[tuple[str, object]], stats: Counter[str], seed: int) -> dict[str, Any]:
    values = [float(hit) for _, hit in items]  # type: ignore[arg-type]
    return {
        "runs": stats["runs"],
        "text_recall": {
            "mean": round(mean(values), 4) if values else None,
            "ci95": _interval(items, seed),
            "hits": int(sum(values)),
            "of": len(values),
        },
        "passages_returned": stats["passages_returned"],
        "passages_other_landmark": stats["passages_other_landmark"],
        "contamination_rate": rate(stats["passages_other_landmark"], stats["passages_returned"]),
        "quoted_passages": stats["quoted_passages"],
        "unsupported_citations": stats["unsupported_citations"],
        "unsupported_citation_rate": rate(stats["unsupported_citations"], stats["quoted_passages"]),
        "quoted_passages_naming_other_landmark": stats["quoted_passages_naming_other_landmark"],
        "verification_issues": stats["verification_issues"],
        "abstained_answers": stats["abstained_answers"],
        "low_support_flags": stats["low_support_flags"],
    }


def _interval(items: Sequence[tuple[str, object]], seed: int) -> list[float] | None:
    def statistic(payloads: Sequence[object]) -> float | None:
        values = [float(p) for p in payloads]  # type: ignore[arg-type]
        return mean(values) if values else None

    interval = group_bootstrap_interval(items, statistic, seed)
    return [round(interval[0], 4), round(interval[1], 4)] if interval else None


def _decision_label(result: PipelineResult) -> str:
    if isinstance(result.decision, Identified):
        return f"identified:{result.decision.top.landmark_id}"
    return f"unknown:{result.decision.reason.value}"
