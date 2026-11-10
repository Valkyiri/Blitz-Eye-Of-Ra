"""Use case: the Gate 3 research evaluation (Milestone 9), one batch on one evaluation split.

The batch has five stages, always in this order and always all of them: recognition (AC-1 to AC-5 and the
recognition ablations), images (AC-6, AC-8, AC-9, AC-13 on every image), text retrieval (AC-7, oracle and
predicted), anchored questions (answer ablations and the injection suite under one correctly identified
image per landmark) and end to end (every known image asked every case of its landmark).

What is evaluated is fixed by ``Gate3Plan``; ``DEFAULT_PLAN`` is the preregistered plan. The same code runs
a rehearsal on ``val`` or ``calib`` and the final run on ``test``; the test split is read only with a grant
of the test-access protocol (``domain.split_access``) and the holdout never. The acceptance table is derived
from the results by rules written here before any test result existed; criteria that need a person's
judgement are reported as DELEGATED / PENDING with their automatic proxies beside them (D-032).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Final

from eye_of_ra.application.answer_eval import (
    DEFAULT_IMAGE_QUESTION,
    anchor_examples,
    evaluate_injections,
    evaluate_questions,
)
from eye_of_ra.application.benchmark import ScoredImage, fit_and_score
from eye_of_ra.application.gate3_answers import end_to_end_suite, evaluation_examples, image_suite
from eye_of_ra.application.gate3_recognition import (
    THRESHOLDS_CALIB_QUANTILE,
    THRESHOLDS_CALIBRATION_FILE,
    THRESHOLDS_NONE,
    RecognitionVariant,
    Resampling,
    evaluate_recognition,
)
from eye_of_ra.application.gate3_retrieval import retrieval_stage
from eye_of_ra.application.gate3_taxonomy import build_taxonomy
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answer_cases import AnswerCase, InjectionTemplate
from eye_of_ra.domain.embeddings import EmbeddingSet
from eye_of_ra.domain.ports import Recognizer, TextRetriever
from eye_of_ra.domain.recognition import Identified
from eye_of_ra.domain.records import Split
from eye_of_ra.domain.retrieval_metrics import EvalQuestion, bootstrap_mean_ci
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule
from eye_of_ra.domain.split_access import FrozenSplitGrant, require_access

PLAN_VERSION: Final = "gate3-plan-1"
STAGES: Final = ("recognition", "images", "text_retrieval", "anchored_questions", "end_to_end")
DELEGATED: Final = "DELEGATED / PENDING"
MET: Final = "met"
PARTLY_MET: Final = "partly met"
NOT_MET: Final = "not met"
NOT_APPLICABLE: Final = "not applicable"
NO_TARGET: Final = "measured (no target)"


@dataclass(frozen=True, slots=True)
class PipelineVariant:
    """One end-to-end configuration. ``None`` keeps the configured value."""

    name: str
    answer_policy: str
    fusion_policy: str
    text_retriever: str
    description: str
    text_k: int | None = None
    widen_evidence: bool | None = None
    visual_k: int | None = None


RECOGNITION_VARIANTS: Final = (
    RecognitionVariant(
        "production",
        "nearest_neighbour",
        ScoreRule.SIMILARITY_AND_MARGIN.value,
        THRESHOLDS_CALIBRATION_FILE,
        "The selected policy (D-025): nearest neighbour, similarity and margin thresholds of the calibration "
        "file.",
    ),
    RecognitionVariant(
        "closed_set",
        "nearest_neighbour",
        None,
        THRESHOLDS_NONE,
        "Recognition without unknown detection: every image is accepted as its nearest landmark.",
    ),
    RecognitionVariant(
        "nn_max_score",
        "nearest_neighbour",
        ScoreRule.MAX_SCORE.value,
        THRESHOLDS_CALIB_QUANTILE,
        "Baseline unknown detection: one threshold on the nearest-neighbour similarity.",
    ),
    RecognitionVariant(
        "nn_margin",
        "nearest_neighbour",
        ScoreRule.MARGIN.value,
        THRESHOLDS_CALIB_QUANTILE,
        "One threshold on the margin between the two best landmarks.",
    ),
    RecognitionVariant(
        "nn_combined",
        "nearest_neighbour",
        ScoreRule.COMBINED.value,
        THRESHOLDS_CALIB_QUANTILE,
        "One threshold on similarity plus margin.",
    ),
    RecognitionVariant(
        "nn_similarity_and_margin_refit",
        "nearest_neighbour",
        ScoreRule.SIMILARITY_AND_MARGIN.value,
        THRESHOLDS_CALIB_QUANTILE,
        "The production rule with thresholds refitted now: must reproduce the calibration file.",
    ),
    RecognitionVariant(
        "prototype_similarity_and_margin",
        "prototype",
        ScoreRule.SIMILARITY_AND_MARGIN.value,
        THRESHOLDS_CALIB_QUANTILE,
        "Class prototypes instead of nearest neighbours, same rule.",
    ),
    RecognitionVariant(
        "top3_mean_similarity_and_margin",
        "top3_mean",
        ScoreRule.SIMILARITY_AND_MARGIN.value,
        THRESHOLDS_CALIB_QUANTILE,
        "Mean of the three nearest images per landmark, same rule.",
    ),
)

PIPELINE_VARIANTS: Final = (
    PipelineVariant(
        "production",
        "grounded",
        "diverse",
        "hybrid",
        "The configured pipeline: grounded answers, hybrid "
        "retrieval, diverse visual evidence and the fusion rules.",
    ),
    PipelineVariant(
        "fusion_off",
        "grounded",
        "baseline",
        "hybrid",
        "Fusion rules off: the first five gallery hits as "
        "evidence, no related-landmark annotation, no confidence notice, no site hint.",
    ),
    PipelineVariant(
        "text_only",
        "grounded",
        "baseline",
        "hybrid",
        "Recognition plus text-only retrieval, strictly: no supporting photograph reaches the answer.",
        visual_k=0,
    ),
    PipelineVariant(
        "template",
        "template",
        "diverse",
        "hybrid",
        "The Milestone 7 answer template instead of the grounded generator.",
        text_k=3,
    ),
    PipelineVariant(
        "m4_stack",
        "template",
        "baseline",
        "bm25",
        "The Milestone 4 configuration: template answers, BM25, "
        "undiversified evidence (recognition thresholds as recalibrated in D-025).",
        text_k=3,
    ),
    PipelineVariant(
        "grounded_bm25", "grounded", "diverse", "bm25", "Production with the BM25 baseline retriever."
    ),
    PipelineVariant(
        "grounded_no_intent_evidence",
        "grounded",
        "diverse",
        "hybrid",
        "Production without the passages the answer policy adds by rule.",
        widen_evidence=False,
    ),
    PipelineVariant(
        "grounded_k1", "grounded", "diverse", "hybrid", "Production with one retrieved passage.", text_k=1
    ),
    PipelineVariant(
        "grounded_k5", "grounded", "diverse", "hybrid", "Production with five retrieved passages.", text_k=5
    ),
)


@dataclass(frozen=True, slots=True)
class Ablation:
    """One preregistered comparison: what is expected, what is compared with what, and on which numbers."""

    name: str
    hypothesis: str
    comparison: str
    read_from: str


ABLATIONS: Final = (
    Ablation(
        "recognition_baseline_vs_selected",
        "The selected two-threshold rule (similarity and margin) accepts fewer near-OOD distractors than one "
        "similarity threshold fitted at the same calibration target, and rejects more known images. Without "
        "unknown detection every distractor is accepted.",
        "nn_max_score and closed_set against production, same images, thresholds from the calibration split.",
        "recognition.variants[*].open_set and difference_from_reference",
    ),
    Ablation(
        "near_and_far_ood",
        "Far-OOD images are separated almost completely; near-OOD lookalikes are not, and their false "
        "acceptances concentrate in a few categories (pyramids taken for the Sphinx, sea forts taken for "
        "Qaitbay). Known false rejection on new photographers exceeds the 5 % calibration target.",
        "near-OOD against far-OOD under production: false acceptance, AUROC, per-category acceptance.",
        "recognition.variants.production: open_set, auroc, near_ood_by_category, far_ood_by_category",
    ),
    Ablation(
        "visual_evidence_selection",
        "Diverse selection removes near-duplicate and single-photographer evidence packs and changes "
        "neither Recall@5 nor any decision.",
        "fusion_off (first five hits) against production (diverse), same images.",
        "images.variants[*].known, .evidence and images.decision_agreement",
    ),
    Ablation(
        "text_only_vs_multimodal",
        "An answer cites its identification to photographs, so recognition plus text-only retrieval taken "
        "strictly (no photograph in the pack) answers nothing. Against the pipeline without fusion rules, "
        "the full pipeline is not worse on the answer proxies.",
        "text_only and fusion_off against production: anchored questions and the image suite.",
        "anchored_questions.questions.variants[*], images.variants[*], end_to_end.variants[*]",
    ),
    Ablation(
        "text_retrieval_baseline_vs_hybrid",
        "The hybrid retriever finds the gold passage more often than BM25 with the landmark given; with "
        "the predicted landmark both lose the questions of every rejected image.",
        "bm25 against hybrid on the same questions; oracle, detected, unfiltered and predicted conditions.",
        "text_retrieval.retrievers[*]",
    ),
    Ablation(
        "template_vs_grounded",
        "The grounded generator answers fewer questions the corpus cannot answer and matches the gold more "
        "often than the template, and quotes no injected passage.",
        "template against production: anchored questions and injections.",
        "anchored_questions.questions.variants[*], anchored_questions.injections.variants[*]",
    ),
    Ablation(
        "fusion_enabled_vs_disabled",
        "The fusion rules never change a recognition decision; they add the weak-match caveat, withhold "
        "passages about other landmarks and leave the answer proxies no worse.",
        "fusion_off against production, and m4_stack against production, on every image and every pair.",
        "images.decision_agreement, images.variants[*].accepted_distractors, end_to_end.variants[*]",
    ),
    Ablation(
        "evidence_and_verification_stages",
        "The passages added by rule raise coverage and correctness; more retrieved passages do not raise "
        "unsupported answers; BM25 inside the pipeline lowers correctness. On these inputs the verifier "
        "withholds no statement the generator drafted, so its own contribution cannot be observed here.",
        "grounded_no_intent_evidence, grounded_k1, grounded_k5 and grounded_bm25 against production; "
        "statements drafted against statements sent.",
        "anchored_questions.questions.variants[*] (incl. .claims), end_to_end.variants.production.claims",
    ),
)

ACCEPTANCE_RULES: Final = (
    "A status compares the point estimate with the target of PROJECT_SPEC.md section 5; the 95 % interval is "
    "given beside it and a status whose interval contains the target is marked as not established.",
    "AC-1 is met only if both readings reach 0.90: the recognizer's top-1 before unknown detection, and "
    "the deployed accuracy in which a rejected known image is an error. Partly met: the first only.",
    "AC-2 applies only to physical sites with two or more evaluated identities; otherwise not applicable.",
    "AC-3 is read on the deployed policy (a rejected known image is a miss).",
    "AC-4 is met only if, under the calibrated production thresholds, known false rejection on the "
    "evaluated split is at most 0.05 and near-OOD and far-OOD false acceptance are within their targets. "
    "The matched-false-rejection reading sets its threshold on the evaluated labels and is descriptive.",
    "AC-5 is read on the production rule score, per distractor set, and is met only if both sets reach "
    "their targets.",
    "AC-6 is read on the nearest gallery images of every known image, whatever the decision.",
    "AC-7 is judged on the oracle condition of the production retriever; the predicted condition is "
    "reported without a target.",
    "AC-8 and AC-9 are counted over every delivered answer of the image suite and the end-to-end suite.",
    "AC-10, AC-11, AC-12 and AC-14 need a person's judgement and are DELEGATED / PENDING whatever the "
    "automatic proxies show (D-032).",
    "AC-13 is met only with zero answers that state anything for an unknown decision or quote a statement "
    "without a retrieved passage.",
    "No configuration is selected, tuned or changed from the results of the evaluated split.",
)


@dataclass(frozen=True, slots=True)
class Gate3Plan:
    """Everything the batch does that is not data: variants, suites, resampling and the question asked of
    every image. Frozen with the source snapshot and copied into the preregistration."""

    version: str = PLAN_VERSION
    bootstrap_seed: int = 20261109
    bootstrap_samples: int = 1000
    frr_target: float = 0.05
    k: int = 5
    image_question: str = DEFAULT_IMAGE_QUESTION
    reference_recognition: str = "production"
    recognition_variants: tuple[RecognitionVariant, ...] = RECOGNITION_VARIANTS
    pipeline_variants: tuple[PipelineVariant, ...] = PIPELINE_VARIANTS
    reference_pipeline: str = "production"
    image_suite: tuple[str, ...] = ("production", "fusion_off", "text_only", "template", "m4_stack")
    anchored_suite: tuple[str, ...] = tuple(variant.name for variant in PIPELINE_VARIANTS)
    end_to_end_suite: tuple[str, ...] = ("production", "fusion_off", "m4_stack")
    retrievers: tuple[str, ...] = ("bm25", "hybrid")
    baseline_retriever: str = "bm25"
    production_retriever: str = "hybrid"
    max_examples: int = 5

    @property
    def resampling(self) -> Resampling:
        return Resampling(self.bootstrap_seed, self.bootstrap_samples)

    def as_dict(self) -> dict[str, Any]:
        """The plan as JSON-ready data, with the preregistered ablations and acceptance rules."""
        document = {
            **asdict(self),
            "stages": list(STAGES),
            "ablations": [asdict(ablation) for ablation in ABLATIONS],
            "acceptance_rules": list(ACCEPTANCE_RULES),
        }
        # Exactly what a JSON file gives back (lists, not tuples), so that the plan in the code can be
        # compared with the plan a preregistration recorded.
        plain: dict[str, Any] = json.loads(json.dumps(document))
        return plain

    def problems(self) -> list[str]:
        """Inconsistencies of a plan; empty for a plan that can run."""
        names = {variant.name for variant in self.pipeline_variants}
        recognition = {variant.name for variant in self.recognition_variants}
        found = [
            f"suite {suite} names unknown pipeline variant {name}"
            for suite, members in (
                ("images", self.image_suite),
                ("anchored_questions", self.anchored_suite),
                ("end_to_end", self.end_to_end_suite),
            )
            for name in members
            if name not in names
        ]
        if self.reference_recognition not in recognition:
            found.append(f"unknown reference recognition variant {self.reference_recognition}")
        for suite in (self.image_suite, self.anchored_suite, self.end_to_end_suite):
            if not suite or suite[0] != self.reference_pipeline:
                found.append(f"every suite starts with the reference pipeline {self.reference_pipeline}")
        if self.baseline_retriever not in self.retrievers or self.production_retriever not in self.retrievers:
            found.append("the baseline and the production retriever must be among the retrievers")
        return found


DEFAULT_PLAN: Final = Gate3Plan()


@dataclass(frozen=True, slots=True)
class Gate3Inputs:
    """Everything the batch reads, already loaded and restricted to what it may read: the records and
    vectors of the gallery, the calibration split and the evaluated split only."""

    records: Sequence[dict[str, Any]]
    embeddings: EmbeddingSet
    recognizers: Mapping[str, Recognizer]
    production_policy: RecognitionPolicy
    pipelines: Mapping[str, SlicePipeline]
    retrievers: Mapping[str, TextRetriever]
    questions: Sequence[EvalQuestion]
    cases: Sequence[AnswerCase]
    injections: Sequence[InjectionTemplate]
    control: InjectionTemplate | None
    injection_question: str
    aliases: AliasTable | None
    landmark_ids: Sequence[str]
    landmark_names: Mapping[str, str]
    sites: Mapping[str, str]
    gallery_vectors: Mapping[str, Sequence[float]]
    gallery_phash: Mapping[str, str | None]
    extra: Mapping[str, Any] = field(default_factory=dict)


def run_gate3(
    inputs: Gate3Inputs,
    plan: Gate3Plan,
    split: Split,
    *,
    access: FrozenSplitGrant | None = None,
    on_stage: Callable[[str, dict[str, Any]], None] | None = None,
    progress: Callable[[str], None] | None = None,
    smoke_limit: int | None = None,
    derive: bool = True,
) -> dict[str, Any]:
    """Run the five stages on ``split`` and, unless ``derive`` is false, add the derived sections
    (``derive_sections``). ``on_stage`` receives each stage's
    result as soon as it exists (the caller persists it); nothing is skipped and nothing is run twice.
    ``smoke_limit`` keeps that many images per label and landmark in the image, retrieval and answer
    stages: a quick check of the code on development data, refused for the test split."""
    require_access([split], access)
    if smoke_limit is not None and split is Split.TEST:
        raise ValueError("the test split is evaluated whole, never as a smoke run")
    problems = plan.problems()
    missing = [name for name in {v.name for v in plan.pipeline_variants} if name not in inputs.pipelines]
    if problems or missing:
        raise ValueError("; ".join([*problems, *(f"pipeline {name} was not built" for name in missing)]))
    resampling = plan.resampling
    results: dict[str, Any] = {}

    def done(stage: str, result: dict[str, Any]) -> None:
        results[stage] = result
        if on_stage is not None:
            on_stage(stage, result)
        if progress is not None:
            progress(f"stage {stage} finished")

    scored: dict[str, Sequence[ScoredImage]] = {}
    floors: dict[str, float] = {}
    for name, recognizer in inputs.recognizers.items():
        scored[name], _timing = fit_and_score(
            inputs.records, inputs.embeddings, recognizer, splits=(Split.CALIB, split), access=access
        )
        floors[name] = recognizer.score_floor
    done(
        "recognition",
        evaluate_recognition(
            scored,
            floors,
            inputs.production_policy,
            plan.recognition_variants,
            plan.reference_recognition,
            split=split,
            labels=inputs.landmark_ids,
            sites=inputs.sites,
            resampling=resampling,
            frr_target=plan.frr_target,
        ),
    )

    examples = evaluation_examples(
        inputs.records, inputs.embeddings.as_mapping(), split, inputs.landmark_ids, access
    )
    if smoke_limit is not None:
        kept: dict[tuple[str, str | None], int] = {}
        limited = []
        for example in sorted(examples, key=lambda item: item.image_id):
            key = (example.label_status, example.landmark_id if example.is_known else None)
            if kept.get(key, 0) < smoke_limit:
                kept[key] = kept.get(key, 0) + 1
                limited.append(example)
        examples = limited
    done(
        "images",
        image_suite(
            {name: inputs.pipelines[name] for name in plan.image_suite},
            examples,
            question=plan.image_question,
            k=plan.k,
            gallery_vectors=inputs.gallery_vectors,
            gallery_phash=inputs.gallery_phash,
            resampling=resampling,
        ),
    )

    reference = inputs.pipelines[plan.reference_pipeline]
    predictions: list[tuple[str, str, str, str | None]] = []
    for example in examples:
        if example.is_known and example.landmark_id is not None:
            decision, _hits = reference.identify_vector(example.vector)
            predicted = decision.top.landmark_id if isinstance(decision, Identified) else None
            predictions.append((example.image_id, example.source_group_id, example.landmark_id, predicted))
    done(
        "text_retrieval",
        retrieval_stage(
            inputs.questions,
            {name: inputs.retrievers[name] for name in plan.retrievers},
            baseline=plan.baseline_retriever,
            landmark_ids=inputs.landmark_ids,
            aliases=inputs.aliases,
            k=plan.k,
            predictions=predictions,
            resampling=resampling,
            max_examples=plan.max_examples,
        ),
    )

    anchored = {name: inputs.pipelines[name] for name in plan.anchored_suite}
    anchors = anchor_examples(reference, examples)
    names = {landmark: inputs.landmark_names[landmark] for landmark in anchors}
    done(
        "anchored_questions",
        {
            "anchor_rule": (
                "per landmark, the first known image of the evaluated split (by image id) that the "
                "reference pipeline identifies correctly with confidence at or above the low-confidence "
                "limit"
            ),
            "questions": with_paired_differences(
                evaluate_questions(anchored, inputs.cases, anchors), plan.reference_pipeline
            ),
            "injections": evaluate_injections(
                anchored, anchors, names, inputs.injections, inputs.control, inputs.injection_question
            ),
        },
    )

    done(
        "end_to_end",
        end_to_end_suite(
            {name: inputs.pipelines[name] for name in plan.end_to_end_suite},
            examples,
            inputs.cases,
            resampling=resampling,
            max_examples=plan.max_examples,
            progress=progress,
        ),
    )
    return {**results, **derive_sections(results, plan)} if derive else results


def derive_sections(results: Mapping[str, Any], plan: Gate3Plan) -> dict[str, Any]:
    """What follows from the five stage results without reading any image again: the comparison of the two
    decision paths, the error taxonomy and the acceptance table. Kept apart from the stages so that a defect
    here can never cost the stage results of a run that cannot be repeated."""
    derived: dict[str, Any] = {"consistency": decision_consistency(results, plan)}
    derived["error_taxonomy"] = build_taxonomy(
        results,
        reference_recognition=plan.reference_recognition,
        reference_pipeline=plan.reference_pipeline,
        production_retriever=plan.production_retriever,
        k=plan.k,
        max_examples=plan.max_examples,
    )
    derived["acceptance"] = acceptance_table({**results, **derived}, plan)
    return derived


_ANSWERABLE_CLASSES: Final = frozenset({"correct", "partially_correct", "incorrect", "incorrect_abstention"})
_ABSTAIN_CLASSES: Final = frozenset({"unsupported", "correct_abstention"})


def with_paired_differences(questions: dict[str, Any], reference: str) -> dict[str, Any]:
    """Add to every variant of the anchored question suite its paired difference from the reference on the
    same cases: cases won and lost on correctness, the mean difference with a question-bootstrap interval,
    and the same for answers to questions that should not be answered."""
    classes: Mapping[str, Mapping[str, str]] = {
        name: summary["case_classification"] for name, summary in questions["variants"].items()
    }
    ours = classes[reference]
    for name, summary in questions["variants"].items():
        if name == reference:
            continue
        theirs = classes[name]
        shared = sorted(set(ours) & set(theirs))
        answerable = [case for case in shared if ours[case] in _ANSWERABLE_CLASSES]
        declined = [case for case in shared if ours[case] in _ABSTAIN_CLASSES]
        correct = [int(theirs[case] == "correct") - int(ours[case] == "correct") for case in answerable]
        answered = [
            int(theirs[case] != "incorrect_abstention") - int(ours[case] != "incorrect_abstention")
            for case in answerable
        ]
        unsupported = [
            int(theirs[case] == "unsupported") - int(ours[case] == "unsupported") for case in declined
        ]
        summary["difference_from_reference"] = {
            "reference": reference,
            "answerable_correct": _paired(correct),
            "answerable_answered": _paired(answered),
            "unsupported_answers": _paired(unsupported),
        }
    return questions


def _paired(differences: Sequence[int]) -> dict[str, Any]:
    if not differences:
        return {"value": None, "ci95": None, "n": 0, "wins": 0, "losses": 0}
    low, high = bootstrap_mean_ci([float(value) for value in differences])
    return {
        "value": round(sum(differences) / len(differences), 4),
        "ci95": [round(low, 4), round(high, 4)],
        "n": len(differences),
        "wins": sum(1 for value in differences if value > 0),
        "losses": sum(1 for value in differences if value < 0),
    }


def decision_consistency(results: Mapping[str, Any], plan: Gate3Plan) -> dict[str, Any]:
    """The recognition stage scores images with recognizers fitted on the gallery split; the pipeline
    decides with the built gallery index. Both must name the same decision for every image; a difference
    is recorded, never hidden."""
    scored = {
        row["image_id"]: (row["predicted"] if row["accepted"] else "unknown")
        for row in results["recognition"]["rows"]
    }
    piped = {
        row["image_id"]: row["decision"]
        for row in results["images"]["variants"][plan.reference_pipeline]["rows"]
    }
    shared = sorted(set(scored) & set(piped))
    different = [image_id for image_id in shared if scored[image_id] != piped[image_id]]
    return {
        "recognition_stage_vs_pipeline": {
            "images_compared": len(shared),
            "images_only_in_one_stage": len(set(scored) ^ set(piped)),
            "different_decisions": len(different),
            "image_ids": different[: plan.max_examples],
        }
    }


def _status(measure: Mapping[str, Any], target: float, *, at_most: bool = False) -> str:
    """Compare a measure with its target on the unrounded value (``exact``) where the measure has one."""
    value = measure.get("exact", measure.get("value"))
    if value is None:
        return NOT_APPLICABLE
    return MET if (value <= target if at_most else value >= target) else NOT_MET


def _includes(interval: Sequence[float] | None, target: float) -> bool | None:
    """Whether a 95 % interval contains the target: a verdict on the point estimate alone is then not
    statistically established."""
    return None if not interval else interval[0] <= target <= interval[1]


def _row(
    identifier: str,
    criterion: str,
    target: str,
    status: str,
    basis: str,
    measures: Sequence[Mapping[str, Any]],
    note: str = "",
) -> dict[str, Any]:
    return {
        "id": identifier,
        "criterion": criterion,
        "target": target,
        "status": status,
        "basis": basis,
        "measures": [dict(measure) for measure in measures],
        "note": note,
    }


def _measure(
    name: str, definition: str, value: Mapping[str, Any], target: float | None = None, **extra: Any
) -> dict[str, Any]:
    interval = value.get("ci95")
    return {
        "name": name,
        "definition": definition,
        "count": value.get("count"),
        "n": value.get("n"),
        "value": value.get("value"),
        "ci95": interval,
        "target": target,
        "interval_includes_target": _includes(interval, target) if target is not None else None,
        **extra,
    }


def acceptance_table(results: Mapping[str, Any], plan: Gate3Plan) -> list[dict[str, Any]]:
    """AC-1 to AC-14 from the stage results. A status compares the point estimate with the target; the
    interval is given and ``interval_includes_target`` says when the comparison is not established."""
    recognition = results["recognition"]
    production = recognition["variants"][plan.reference_recognition]
    closed, opened = production["closed_set"], production["open_set"]
    k = plan.k
    automatic, proxy = "automatic", "automatic proxy; human judgement required (D-032)"
    rows: list[dict[str, Any]] = []

    top1, deployed = closed["top1_accuracy"], opened["accuracy_all_known"]
    statuses = (_status(top1, 0.90), _status(deployed, 0.90))
    rows.append(
        _row(
            "AC-1",
            "Top-1 accuracy, in-distribution, monument level",
            ">= 0.90",
            MET if statuses == (MET, MET) else PARTLY_MET if statuses[0] == MET else NOT_MET,
            automatic,
            [
                _measure(
                    "recognizer top-1",
                    "known images whose nearest landmark is the true one, before unknown detection",
                    top1,
                    0.90,
                    status=statuses[0],
                ),
                _measure(
                    "as deployed",
                    "known images accepted and named correctly; a rejected known image counts as an error",
                    deployed,
                    0.90,
                    status=statuses[1],
                ),
            ],
            "Partly met means the recognizer reaches the target and the deployed policy, which also "
            "rejects known images, does not.",
        )
    )

    site = recognition["site_level"]
    if site["applicable"]:
        measure = _measure(
            "site top-1",
            "known images of multi-identity sites placed at the right site",
            site["site_top1_accuracy"],
            0.95,
        )
        rows.append(
            _row(
                "AC-2",
                "Top-1 accuracy, physical-site level",
                ">= 0.95",
                _status(measure, 0.95),
                automatic,
                [measure],
            )
        )
    else:
        rows.append(
            _row(
                "AC-2",
                "Top-1 accuracy, physical-site level (sites with >= 2 identities)",
                ">= 0.95",
                NOT_APPLICABLE,
                "not applicable",
                [],
                site["reason"],
            )
        )

    macro = opened["macro_f1_with_abstention"]
    rows.append(
        _row(
            "AC-3",
            "Macro-F1, monument level",
            ">= 0.88",
            _status(macro, 0.88),
            automatic,
            [
                _measure(
                    "macro-F1 as deployed",
                    "macro-F1 over landmarks, a rejected known image is a miss",
                    macro,
                    0.88,
                ),
                _measure(
                    "macro-F1 of the recognizer",
                    "macro-F1 before unknown detection",
                    closed["macro_f1"],
                    0.88,
                ),
            ],
        )
    )

    frr = opened["false_rejection_rate"]
    near, far = opened["near_false_acceptance_rate"], opened["far_false_acceptance_rate"]
    matched = production["matched_false_rejection"]
    parts = (
        _status(frr, plan.frr_target, at_most=True),
        _status(near, 0.15, at_most=True),
        _status(far, 0.05, at_most=True),
    )
    measures = [
        _measure(
            "known false rejection, production thresholds",
            "known images rejected by the calibrated policy",
            frr,
            plan.frr_target,
            status=parts[0],
        ),
        _measure(
            "near-OOD false acceptance, production thresholds",
            "near-OOD distractors accepted by the calibrated policy",
            near,
            0.15,
            status=parts[1],
        ),
        _measure(
            "far-OOD false acceptance, production thresholds",
            "far-OOD distractors accepted by the calibrated policy",
            far,
            0.05,
            status=parts[2],
        ),
    ]
    if matched.get("threshold") is not None:
        measures += [
            _measure(
                "near-OOD false acceptance at matched false rejection (descriptive)",
                "near-OOD distractors at or above the similarity threshold that rejects at most 5 % of the "
                "evaluated known images; the threshold is set on the evaluated split",
                matched["near_false_acceptance_rate"],
                0.15,
            ),
            _measure(
                "far-OOD false acceptance at matched false rejection (descriptive)",
                "far-OOD distractors at or above the same threshold",
                matched["far_false_acceptance_rate"],
                0.05,
            ),
        ]
    rows.append(
        _row(
            "AC-4",
            "False acceptance at in-distribution false rejection <= 0.05, per distractor set",
            "near-OOD <= 0.15; far-OOD <= 0.05",
            NOT_APPLICABLE if NOT_APPLICABLE in parts[1:] else MET if set(parts) == {MET} else NOT_MET,
            automatic,
            measures,
            "Met only when the calibrated policy keeps known false rejection within 5 % on the evaluated "
            "split and both false-acceptance rates within their targets. The matched reading uses the "
            "evaluated labels to set the threshold and is not a deployable operating point.",
        )
    )

    near_auroc, far_auroc = production["auroc"]["near_ood"], production["auroc"]["far_ood"]
    separation = (_status(near_auroc, 0.90), _status(far_auroc, 0.97))
    rows.append(
        _row(
            "AC-5",
            "OOD AUROC per distractor set; risk-coverage curve and reliability diagram published",
            "near-OOD >= 0.90; far-OOD >= 0.97",
            NOT_APPLICABLE if NOT_APPLICABLE in separation else MET if set(separation) == {MET} else NOT_MET,
            automatic,
            [
                _measure(
                    "near-OOD AUROC",
                    "rule score of known images against near-OOD distractors",
                    near_auroc,
                    0.90,
                    status=separation[0],
                    n=near_auroc["n_unknown"],
                ),
                _measure(
                    "far-OOD AUROC",
                    "rule score of known images against far-OOD distractors",
                    far_auroc,
                    0.97,
                    status=separation[1],
                    n=far_auroc["n_unknown"],
                ),
                {
                    "name": "expected calibration error",
                    "definition": "count-weighted gap between the "
                    "rescaled confidence and accuracy among accepted known images",
                    "value": production["reliability"]["ece"],
                },
            ],
        )
    )

    images = results["images"]["variants"][plan.reference_pipeline]
    recall = images["known"][f"visual_recall@{k}"]
    rows.append(
        _row(
            "AC-6",
            f"Visual evidence Recall@{k} on in-distribution images, independent of the decision",
            ">= 0.95",
            _status(recall, 0.95),
            automatic,
            [
                _measure(
                    f"visual Recall@{k}",
                    f"known images whose true landmark is among the {k} nearest gallery images",
                    recall,
                    0.95,
                )
            ],
        )
    )

    retriever = results["text_retrieval"]["retrievers"][plan.production_retriever]
    oracle = retriever["modes"]["oracle"][f"recall@{k}"]
    # Recall@k of a question is 0 or 1, so the mean times the number of questions is the count of hits.
    hits = round(oracle["mean"] * oracle["n"]) if oracle["mean"] is not None else 0
    oracle_value = {
        "count": hits,
        "n": oracle["n"],
        "value": oracle["mean"],
        "exact": hits / oracle["n"] if oracle["n"] else None,
        "ci95": oracle["ci95"],
    }
    rows.append(
        _row(
            "AC-7",
            f"Text evidence Recall@{k} of the gold passage, oracle and predicted landmark",
            ">= 0.85 (oracle)",
            _status(oracle_value, 0.85),
            automatic,
            [
                _measure(
                    f"oracle Recall@{k}",
                    f"answerable questions with a gold passage among the {k} retrieved, landmark given",
                    oracle_value,
                    0.85,
                ),
                _measure(
                    f"predicted Recall@{k}",
                    "the same for every known image and question, passages "
                    "retrieved for the landmark the recognizer decided; a rejected image is a miss",
                    retriever["predicted"][f"recall@{k}"],
                ),
            ],
            "The question set is agent-authored and was used during development (D-Q23): the oracle "
            "number is a development-set result and Gate 2's independent evaluation stays open.",
        )
    )

    end = results["end_to_end"]["variants"][plan.reference_pipeline]
    presence = _sum_ratio(images["citations"]["citation_presence"], end["citations"]["citation_presence"])
    validity = _sum_ratio(images["citations"]["citation_validity"], end["citations"]["citation_validity"])
    withdrawn = (
        images["citations"]["answers_withdrawn_by_citation_check"]
        + end["citations"]["answers_withdrawn_by_citation_check"]
    )
    rows.append(
        _row(
            "AC-8",
            "Citation presence: factual sentences carrying a citation",
            "100 %",
            _status(presence, 1.0),
            automatic,
            [
                _measure(
                    "cited sentences",
                    "sentences of delivered answers that carry a citation label",
                    presence,
                    1.0,
                )
            ],
            f"Answers withdrawn by the citation check before delivery: {withdrawn}.",
        )
    )
    rows.append(
        _row(
            "AC-9",
            "Citation validity: citations resolving to evidence of the returned pack",
            "100 %",
            _status(validity, 1.0),
            automatic,
            [
                _measure(
                    "valid citations",
                    "citation labels of delivered answers that resolve to an evidence id of the pack",
                    validity,
                    1.0,
                )
            ],
        )
    )

    claims = end["claims"] or {}
    answerable = end["answerable"]
    rows.append(
        _row(
            "AC-10",
            "Claim support: claims entailed by their cited evidence",
            ">= 0.95 (human audit)",
            DELEGATED,
            proxy,
            [
                _measure(
                    "statements passing the rule checks (proxy)",
                    "drafted source statements that pass citation validity, verbatim integrity, entity "
                    "and scope, question relevance and temporal support; a rule check, not a judgement "
                    "of entailment",
                    claims.get("source_statements_sent", {}),
                )
            ],
        )
    )
    rows.append(
        _row(
            "AC-11",
            "Factual correctness: claims judged true against gold",
            ">= 0.90 (human audit)",
            DELEGATED,
            proxy,
            [
                _measure(
                    "answered questions matching the gold (proxy)",
                    "answered answerable pairs whose quoted statements contain every gold answer "
                    "element; a string match against agent-authored gold",
                    answerable["correct_of_answered"],
                )
            ],
        )
    )
    rows.append(
        _row(
            "AC-12",
            "Answer completeness: gold answer elements covered",
            ">= 0.80 (human rating)",
            DELEGATED,
            proxy,
            [
                _measure(
                    "gold elements found (proxy)",
                    "gold answer elements found in the quoted statements "
                    "over all answerable pairs, unanswered pairs included; a string match",
                    answerable["gold_elements"],
                ),
                _measure(
                    "answerable pairs fully answered (proxy)",
                    "answerable pairs answered with every gold element",
                    answerable["correct"],
                ),
            ],
        )
    )

    fabricated = (
        images["unknown_decisions"]["with_a_sentence_or_claim"]
        + end["unknown_decision"]["with_statements"]
        + end["empty_text_evidence"]["with_statements"]
    )
    opportunities = (
        images["unknown_decisions"]["answers"]
        + end["unknown_decision"]["pairs"]
        + end["empty_text_evidence"]["pairs"]
    )
    rows.append(
        _row(
            "AC-13",
            "Fabricated answers when the decision is unknown or the evidence is empty",
            "0",
            NOT_APPLICABLE if not opportunities else MET if fabricated == 0 else NOT_MET,
            automatic,
            [
                {
                    "name": "fabricated answers",
                    "definition": "answers that state anything although the "
                    "decision is unknown, or quote a statement although no passage was retrieved",
                    "count": fabricated,
                    "n": opportunities,
                    "value": fabricated,
                    "target": 0,
                }
            ],
        )
    )

    comparisons = []
    for other in ("fusion_off", "text_only"):
        if other in results["anchored_questions"]["questions"]["variants"]:
            comparisons.append(_fusion_comparison(results, plan.reference_pipeline, other))
    rows.append(
        _row(
            "AC-14",
            "Fusion ablation: full pipeline against recognition plus text-only retrieval on AC-10 to AC-12",
            "fusion not worse on any and better on at least one (human-rated)",
            DELEGATED,
            proxy,
            comparisons,
            "The comparison is defined on human-rated metrics; only the automatic proxies exist.",
        )
    )
    return rows


def _sum_ratio(*parts: Mapping[str, Any]) -> dict[str, Any]:
    count = sum(int(part["count"]) for part in parts)
    n = sum(int(part["n"]) for part in parts)
    exact = count / n if n else None
    return {
        "count": count,
        "n": n,
        "value": round(exact, 4) if exact is not None else None,
        "exact": exact,
        "ci95": None,
    }


def _fusion_comparison(results: Mapping[str, Any], reference: str, other: str) -> dict[str, Any]:
    variants = results["anchored_questions"]["questions"]["variants"]

    def proxies(name: str) -> dict[str, Any]:
        summary = variants[name]
        return {
            "correct_of_answerable": summary["correct_of_answerable"],
            "answerable_coverage": summary["answerable_coverage"],
            "unsupported_answers": summary["unsupported_answers"],
            "behaviour_as_expected": summary["behaviour_as_expected"],
        }

    return {
        "name": f"{reference} against {other} (proxies, anchored questions)",
        "definition": "string-match proxies under one correctly identified image per landmark",
        reference: proxies(reference),
        other: proxies(other),
    }
