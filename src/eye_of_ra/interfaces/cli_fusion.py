"""Fusion command (Milestone 7): ``evaluate-fusion`` runs every admitted image of the development
splits (``val``, ``calib``) through the pipeline under each fusion policy using the cached embeddings,
measures visual evidence quality, abstention preservation and text behaviour under the predicted identity,
times a sample of real images end to end, and writes a versioned report."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from eye_of_ra import __version__
from eye_of_ra.adapters.corpus import CorpusError, read_aliases
from eye_of_ra.adapters.embeddings_io import load_embeddings
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.adapters.question_set import QuestionSetError, load_question_set, question_set_digest
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.fusion_eval import evaluate_fusion, examples_from_records
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answers import AnswerPolicy
from eye_of_ra.domain.records import Split
from eye_of_ra.domain.retrieval_metrics import percentile
from eye_of_ra.domain.visual_evidence import FusionPolicy
from eye_of_ra.interfaces.composition import (
    PipelineUnavailableError,
    build_pipeline,
    load_provenance,
    make_store,
    slice_paths,
)

EXIT_OK = 0
EXIT_USAGE = 2
DEFAULT_QUESTIONS = Path("data/corpus/eval/questions-0.1.0.json")
FUSION_EVAL_TEXT_K = 3
"""Text passages per answer in the Milestone 7 evaluation (the pipeline default at that time)."""


def register(commands: Any, settings: Settings) -> None:
    evaluate = commands.add_parser(
        "evaluate-fusion", help="evaluate visual evidence and fusion policies on the development splits"
    )
    evaluate.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    evaluate.add_argument(
        "--splits", default="val,calib", help="comma list of development splits (val, calib)"
    )
    evaluate.add_argument("--policies", default="baseline,diverse", help="comma list of fusion policies")
    evaluate.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS, help="question set JSON")
    evaluate.add_argument(
        "--max-questions", type=int, default=3, help="questions per correctly identified image"
    )
    evaluate.add_argument("--k", type=int, default=5, help="depth for visual Recall@k")
    evaluate.add_argument(
        "--latency-sample", type=int, default=16, help="real images timed end to end per policy (0 to skip)"
    )
    evaluate.add_argument(
        "--out", type=Path, default=None, help="report path (default artifacts/<slice>/fusion_eval.json)"
    )
    evaluate.set_defaults(handler=cmd_evaluate_fusion)


def cmd_evaluate_fusion(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    registry = load_registry(settings.registry_path)
    try:
        splits = [Split(name.strip()) for name in args.splits.split(",") if name.strip()]
        policies = [FusionPolicy(name.strip()) for name in args.policies.split(",") if name.strip()]
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    try:
        _header, questions = load_question_set(args.questions)
        aliases = read_aliases(paths.corpus_dir) or AliasTable.from_registry(registry)
    except (QuestionSetError, CorpusError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    try:
        pipelines: dict[str, SlicePipeline] = {
            policy.value: build_pipeline(
                settings, fusion_policy=policy, answer_policy=AnswerPolicy.TEMPLATE, text_k=FUSION_EVAL_TEXT_K
            )
            for policy in policies
        }
    except PipelineUnavailableError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    first = next(iter(pipelines.values()))
    try:
        cached = load_embeddings(paths.artifacts_dir / "embeddings", first.model_id)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: no embedding cache for {first.model_id} (run embed-splits): {exc}", file=sys.stderr)
        return EXIT_USAGE
    records = read_manifest_records(paths.manifest)
    try:
        examples = examples_from_records(records, cached.as_mapping(), splits, spec.landmark_ids)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    index = NumpyGalleryIndex.load(paths.gallery_dir)
    gallery_vectors = dict(zip(index.image_ids, index.vectors, strict=True))
    gallery_phash = {image_id: item.phash for image_id, item in load_provenance(records).valid.items()}
    started = time.perf_counter()
    report = evaluate_fusion(
        pipelines,
        examples,
        questions,
        gallery_vectors=gallery_vectors,
        gallery_phash=gallery_phash,
        aliases=aliases,
        k=args.k,
        max_questions_per_image=args.max_questions,
    )
    report["evaluation_seconds"] = round(time.perf_counter() - started, 1)
    if args.latency_sample > 0:
        report["latency_ms"] = measure_latency(
            pipelines, records, paths.manifest, settings, examples, args.latency_sample
        )
    report.update(
        {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "package_version": __version__,
            "git_commit": git_commit(),
            "slice_id": spec.slice_id,
            "dataset_version": spec.dataset_version,
            "splits": [split.value for split in splits],
            "encoder": first.model_id,
            "gallery_size": index.size,
            "excluded_gallery_images": len(load_provenance(records).excluded),
            "policy_metadata": {name: pipeline.policy_metadata for name, pipeline in pipelines.items()},
            "question_set": {"path": str(args.questions), "sha256": question_set_digest(args.questions)},
            "max_questions_per_image": args.max_questions,
        }
    )
    out = args.out or (paths.artifacts_dir / "fusion_eval.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    for name, summary in report["policies"].items():
        known, evidence, text = summary["known"], summary["evidence"], summary["questions"]
        print(
            f"{name:9} known n={known['n']} visual_recall@{args.k}="
            f"{known[f'visual_recall@{args.k}']['mean']} "
            f"{known[f'visual_recall@{args.k}']['ci95']} identified {known['identified_correct']}/"
            f"{known['identified_wrong']}/{known['unknown']} (correct/wrong/unknown) | evidence packs "
            f"{evidence['packs']} mean images {evidence['mean_images']} photographers "
            f"{evidence['mean_distinct_photographers']} single-photographer "
            f"{evidence['single_photographer_packs']} "
            f"duplicate pairs {evidence['near_duplicate_pairs_inside_packs']} | questions {text['runs']} "
            f"text recall {text['text_recall']['mean']} contamination {text['contamination_rate']} "
            f"other-landmark quotes {text['quoted_passages_naming_other_landmark']} unsupported "
            f"{text['unsupported_citations']}"
        )
    if "decision_agreement" in report:
        print(f"decision agreement: {report['decision_agreement']}")
    if "latency_ms" in report:
        print(f"latency: {report['latency_ms']}")
    print(f"written {out}")
    return EXIT_OK


def measure_latency(
    pipelines: dict[str, SlicePipeline],
    records: list[dict[str, Any]],
    manifest: Path,
    settings: Settings,
    examples: Any,
    sample: int,
) -> dict[str, Any]:
    """End-to-end wall time (decode already done; encode + recognise + fuse + compose) on real images of the
    development splits, with and without a question."""
    store = make_store(settings)
    image_ids = [
        example.image_id for example in examples if example.is_known and store.exists(example.image_id)
    ]
    chosen = image_ids[:sample]
    timings: dict[str, Any] = {"sample": len(chosen), "manifest": str(manifest)}
    for name, pipeline in pipelines.items():
        plain: list[float] = []
        asked: list[float] = []
        for image_id in chosen:
            image = store.load(image_id)
            start = time.perf_counter()
            pipeline.answer(image, None)
            plain.append((time.perf_counter() - start) * 1000)
            start = time.perf_counter()
            pipeline.answer(image, "When was it built and by whom?")
            asked.append((time.perf_counter() - start) * 1000)
        timings[name] = {
            "overview_p50": round(percentile(plain, 50), 1) if plain else None,
            "overview_p95": round(percentile(plain, 95), 1) if plain else None,
            "question_p50": round(percentile(asked, 50), 1) if asked else None,
            "question_p95": round(percentile(asked, 95), 1) if asked else None,
        }
    return timings


def git_commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],  # noqa: S607 - git resolved on PATH, as the CI runner does
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None
