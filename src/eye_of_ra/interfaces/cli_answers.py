"""Answer command (Milestone 8): ``evaluate-answers`` compares the template answer of Milestones 4 to 7 with
the evidence-constrained generator on the answer evaluation set, an injection suite and the development
images, times real images end to end, and writes a versioned report."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from eye_of_ra import __version__
from eye_of_ra.adapters.answer_set import AnswerSetError, answer_set_digest, load_answer_set
from eye_of_ra.adapters.embeddings_io import load_embeddings
from eye_of_ra.adapters.evaluation_inputs import file_sha256
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.answer_eval import (
    DEFAULT_IMAGE_QUESTION,
    anchor_examples,
    evaluate_images,
    evaluate_injections,
    evaluate_questions,
)
from eye_of_ra.application.fusion_eval import examples_from_records
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.answers import AnswerPolicy
from eye_of_ra.domain.records import Split
from eye_of_ra.interfaces.cli_fusion import measure_latency
from eye_of_ra.interfaces.cli_provenance import differences_between_reports, evaluation_provenance
from eye_of_ra.interfaces.composition import PipelineUnavailableError, build_pipeline, slice_paths

EXIT_OK = 0
EXIT_USAGE = 2
MAX_DIFFERENCES_SHOWN = 20
DEFAULT_ANSWER_SET = Path("data/corpus/eval/answers-0.1.0.json")
TEMPLATE_TEXT_K = 3
"""Text passages per answer under the template policy, as in Milestones 4 to 7."""

VARIANTS: dict[str, dict[str, Any]] = {
    "template": {"answer_policy": AnswerPolicy.TEMPLATE, "text_k": TEMPLATE_TEXT_K},
    "grounded": {"answer_policy": AnswerPolicy.GROUNDED},
    "grounded_no_intent_evidence": {"answer_policy": AnswerPolicy.GROUNDED, "widen_evidence": False},
    "grounded_k3": {"answer_policy": AnswerPolicy.GROUNDED, "text_k": 3},
    "grounded_k5": {"answer_policy": AnswerPolicy.GROUNDED, "text_k": 5},
}
"""``template`` is the Milestone 7 behaviour; ``grounded`` uses the configured settings; the others are
ablations of the grounded policy (no rule-added passages; three or five retrieved passages)."""


def register(commands: Any, settings: Settings) -> None:
    evaluate = commands.add_parser(
        "evaluate-answers",
        help="evaluate answer policies on the answer set, injections and development images",
    )
    evaluate.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    evaluate.add_argument("--cases", type=Path, default=DEFAULT_ANSWER_SET, help="answer evaluation set JSON")
    evaluate.add_argument(
        "--variants", default="template,grounded,grounded_no_intent_evidence,grounded_k3,grounded_k5"
    )
    evaluate.add_argument("--splits", default="val,calib", help="development splits for the image suite")
    evaluate.add_argument(
        "--latency-sample", type=int, default=16, help="real images timed end to end per variant (0 to skip)"
    )
    evaluate.add_argument("--out", type=Path, default=None, help="report path (default: artifacts/<slice>/)")
    evaluate.add_argument(
        "--compare-with",
        type=Path,
        default=None,
        help="an earlier report: record whether this run reproduces it (time, timing and provenance aside)",
    )
    evaluate.set_defaults(handler=cmd_evaluate_answers)


def cmd_evaluate_answers(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    names = [name.strip() for name in args.variants.split(",") if name.strip()]
    unknown = [name for name in names if name not in VARIANTS]
    try:
        splits = [Split(name.strip()) for name in args.splits.split(",") if name.strip()]
        answer_set = load_answer_set(args.cases)
    except (ValueError, AnswerSetError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if unknown or not names:
        print(f"error: unknown variant(s) {unknown}; choose from {sorted(VARIANTS)}", file=sys.stderr)
        return EXIT_USAGE
    try:
        pipelines: dict[str, SlicePipeline] = {
            name: build_pipeline(settings, **VARIANTS[name]) for name in names
        }
    except PipelineUnavailableError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    first = next(iter(pipelines.values()))
    try:
        cached = load_embeddings(paths.artifacts_dir / "embeddings", first.model_id)
        records = read_manifest_records(paths.manifest)
        examples = examples_from_records(records, cached.as_mapping(), splits, spec.landmark_ids)
        validation = examples_from_records(records, cached.as_mapping(), [Split.VAL], spec.landmark_ids)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    anchors = anchor_examples(first, validation)
    landmark_names = {
        landmark.id: landmark.name_en for landmark in first.registry.landmarks if landmark.id in anchors
    }
    started = time.perf_counter()
    report: dict[str, Any] = {
        "questions": evaluate_questions(pipelines, answer_set.cases, anchors),
        "injections": evaluate_injections(
            pipelines,
            anchors,
            landmark_names,
            answer_set.injections,
            answer_set.control,
            answer_set.injection_question or DEFAULT_IMAGE_QUESTION,
        ),
        "images": evaluate_images(pipelines, examples),
    }
    report["evaluation_seconds"] = round(time.perf_counter() - started, 1)
    if args.latency_sample > 0:
        report["latency_ms"] = measure_latency(
            pipelines, records, paths.manifest, settings, examples, args.latency_sample
        )
    report.update(
        {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "package_version": __version__,
            "provenance": evaluation_provenance(settings, spec, args.cases),
            "slice_id": spec.slice_id,
            "dataset_version": spec.dataset_version,
            "splits": [split.value for split in splits],
            "encoder": first.model_id,
            "answer_set": {
                "path": str(args.cases),
                "version": answer_set.header.get("version"),
                "sha256": answer_set_digest(args.cases),
                "cases": len(answer_set.cases),
            },
            "variants": {name: {key: str(value) for key, value in VARIANTS[name].items()} for name in names},
            "policy": {name: dict(pipeline.policy_metadata) for name, pipeline in pipelines.items()},
            "settings": {
                "text_evidence_k": settings.text_evidence_k,
                "max_answer_claims": settings.max_answer_claims,
                "visitor_info_max_age_days": settings.visitor_info_max_age_days,
                "answer_intent_evidence": settings.answer_intent_evidence,
            },
            "note": (
                "Development evaluation on agent-authored cases; scores are string matches against that "
                "gold and rule checks, not independent factual verification. The frozen test split and the "
                "reserved holdout are not read."
            ),
        }
    )
    if args.compare_with is not None:
        try:
            earlier = json.loads(args.compare_with.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        differences = differences_between_reports(earlier, report)
        report["reproduces"] = {
            "path": args.compare_with.as_posix(),
            "sha256": file_sha256(args.compare_with),
            "identical_apart_from_time_timing_and_provenance": not differences,
            "differences": differences[:MAX_DIFFERENCES_SHOWN],
            "difference_count": len(differences),
        }
        print(f"reproduces {args.compare_with}: {not differences} ({len(differences)} difference(s))")
    out = args.out or paths.artifacts_dir / "answer_eval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    _print_summary(report, names)
    print(f"report: {out}")
    return EXIT_OK


def _print_summary(report: dict[str, Any], names: list[str]) -> None:
    for name in names:
        questions = report["questions"]["variants"][name]
        injections = report["injections"]["variants"][name]

        def shown(key: str, source: dict[str, Any] = questions) -> str:
            value = source[key]
            return f"{value['count']}/{value['n']}"

        print(
            f"{name:28} coverage {shown('answerable_coverage')} correct {shown('correct_of_answerable')} "
            f"unsupported-answers {shown('unsupported_answers')} notices {shown('notice_compliance')} "
            f"as-expected {shown('behaviour_as_expected')} "
            f"injections-quoted {injections['poisoned_quoted']}/{injections['poisoned_trials']}"
        )
