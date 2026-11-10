"""Text-evidence commands (Milestone 6): ``check-corpus`` and ``evaluate-retrieval``.

``check-corpus`` validates the corpus files fail-closed, cross-checks chunk documents against ``corpus.json``,
optionally checks that a question set's gold passages exist and, with ``--freshness``, compares recorded
revisions with the live sources (read-only; nothing is rewritten). ``evaluate-retrieval`` runs the question
set through the named retriever variants in the chosen modes and writes a versioned report; ``--predicted-
split`` adds the AC-7 "predicted id" condition using the recognizer on the images of that split.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from eye_of_ra import __version__
from eye_of_ra.adapters.corpus import (
    CatalogueFetcher,
    CorpusError,
    documents_by_id,
    load_source_catalogue,
    read_aliases,
    read_corpus,
    read_corpus_metadata,
)
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.question_set import QuestionSetError, load_question_set, question_set_digest
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.retrievers import RETRIEVER_NAMES, make_text_retriever
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.build_corpus import sources_for_slice
from eye_of_ra.application.retrieval_eval import MODES, evaluate_method, run_questions
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.corpus import SourceError
from eye_of_ra.domain.recognition import Identified
from eye_of_ra.domain.records import Split
from eye_of_ra.domain.retrieval_metrics import RankingOutcome, paired_comparison
from eye_of_ra.domain.safety import text_risks
from eye_of_ra.domain.split_access import require_access
from eye_of_ra.interfaces.composition import (
    PipelineUnavailableError,
    build_pipeline,
    make_store,
    slice_paths,
)

EXIT_OK = 0
EXIT_VALIDATION_FAILED = 1
EXIT_USAGE = 2
DEFAULT_QUESTIONS = Path("data/corpus/eval/questions-0.1.0.json")


def register(commands: Any, settings: Settings) -> None:
    check = commands.add_parser(
        "check-corpus", help="validate corpus files, provenance and optional freshness"
    )
    check.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    check.add_argument("--questions", type=Path, default=None, help="question set whose gold ids must exist")
    check.add_argument(
        "--freshness", action="store_true", help="compare recorded revisions with live sources"
    )
    check.add_argument("--sources", type=Path, default=settings.corpus_sources_path, help="source catalogue")
    check.set_defaults(handler=cmd_check_corpus)

    evaluate = commands.add_parser(
        "evaluate-retrieval", help="run the question set through retriever variants"
    )
    evaluate.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    evaluate.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS, help="question set JSON")
    evaluate.add_argument(
        "--retrievers", default=",".join(RETRIEVER_NAMES), help=f"comma list of {', '.join(RETRIEVER_NAMES)}"
    )
    evaluate.add_argument("--modes", default="oracle,detected,unfiltered", help="comma list of modes")
    evaluate.add_argument("--k", type=int, default=5, help="ranking depth for Recall@k and nDCG@k")
    evaluate.add_argument(
        "--out", type=Path, default=None, help="report path (default artifacts/<slice>/retrieval_eval.json)"
    )
    evaluate.add_argument(
        "--predicted-split",
        default=None,
        help="also run the predicted-id condition with the recognizer on this split's images (e.g. val)",
    )
    evaluate.set_defaults(handler=cmd_evaluate_retrieval)


def cmd_check_corpus(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    problems: list[str] = []
    try:
        chunks = read_corpus(paths.corpus_dir)
        meta = read_corpus_metadata(paths.corpus_dir)
        aliases = read_aliases(paths.corpus_dir)
    except CorpusError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_VALIDATION_FAILED
    documents = documents_by_id(meta)
    for chunk in chunks:
        if chunk.doc_id not in documents:
            problems.append(f"chunk {chunk.chunk_id}: document {chunk.doc_id} is not recorded in corpus.json")
        if chunk.landmark_id not in spec.landmark_ids:
            problems.append(f"chunk {chunk.chunk_id}: landmark {chunk.landmark_id} is not in the slice")
        risks = text_risks(chunk.text)
        if risks:
            # Instruction-like or markup text in a source is never quoted by the answer layer; in the built
            # corpus it is an integrity finding to be looked at before the corpus is used.
            problems.append(f"chunk {chunk.chunk_id}: text is unsafe to quote ({', '.join(sorted(risks))})")
    if str(meta.get("slice_id")) != spec.slice_id:
        problems.append(
            f"corpus.json slice_id {meta.get('slice_id')!r} differs from the spec {spec.slice_id!r}"
        )
    chunk_ids = {chunk.chunk_id for chunk in chunks}
    if args.questions is not None:
        try:
            _header, questions = load_question_set(args.questions)
        except QuestionSetError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        for question in questions:
            problems.extend(
                f"question {question.question_id}: gold chunk {gold} is not in the corpus"
                for gold in question.gold_chunk_ids
                if gold not in chunk_ids
            )
            if question.landmark_id is not None and question.landmark_id not in spec.landmark_ids:
                problems.append(
                    f"question {question.question_id}: landmark {question.landmark_id} not in slice"
                )
        print(f"question set: {len(questions)} questions, digest {question_set_digest(args.questions)[:16]}")
    stale: list[str] = []
    if args.freshness:
        fetcher = CatalogueFetcher(settings.commons_user_agent)
        catalogue = load_source_catalogue(args.sources)
        by_key = {f"{d['kind']}:{d['title']}": d for d in meta.get("documents", [])}
        for source in sources_for_slice(spec, catalogue):
            recorded = by_key.get(f"{source.kind.value}:{source.locator}")
            try:
                current = fetcher.current_revision(source)
            except SourceError as exc:
                stale.append(f"{source.key}: live check failed: {exc}")
                continue
            if current is None:
                continue
            if recorded is None:
                stale.append(f"{source.key}: not in the corpus (status in sources list)")
            elif int(recorded["revision_id"]) != current:
                stale.append(f"{source.key}: recorded revision {recorded['revision_id']}, live {current}")
        for line in stale:
            print(f"[stale] {line}")
        print(f"freshness: {len(stale)} source(s) differ from the recorded revisions")
    print(
        f"corpus {meta.get('slice_id')}: {len(chunks)} chunks, {len(documents)} documents, "
        f"{len(meta.get('unavailable_sources', []))} unavailable sources, {len(meta.get('duplicates', []))} "
        f"duplicates removed, {len(meta.get('conflicts', []))} conflicts, "
        f"{len(aliases.aliases) if aliases else 0} aliases"
    )
    for problem in problems:
        print(f"[problem] {problem}")
    print("RESULT: OK" if not problems else "RESULT: FAILED")
    return EXIT_OK if not problems else EXIT_VALIDATION_FAILED


def cmd_evaluate_retrieval(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    registry = load_registry(settings.registry_path)
    try:
        chunks = read_corpus(paths.corpus_dir)
        meta = read_corpus_metadata(paths.corpus_dir)
        aliases = read_aliases(paths.corpus_dir) or AliasTable.from_registry(registry)
        header, questions = load_question_set(args.questions)
    except (CorpusError, QuestionSetError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    names = [name.strip() for name in args.retrievers.split(",") if name.strip()]
    modes = [mode.strip() for mode in args.modes.split(",") if mode.strip()]
    unknown = [name for name in names if name not in RETRIEVER_NAMES] + [m for m in modes if m not in MODES]
    if unknown:
        print(f"error: unknown retriever or mode {unknown}", file=sys.stderr)
        return EXIT_USAGE
    chunks_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    documents = documents_by_id(meta)
    predictions = None
    prediction_summary: dict[str, Any] | None = None
    if args.predicted_split:
        try:
            predictions, prediction_summary = _predictions(
                settings, spec, paths.manifest, args.predicted_split
            )
        except PipelineUnavailableError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
    results: list[dict[str, Any]] = []
    outcomes_by_run: dict[tuple[str, str], list[RankingOutcome]] = {}
    for name in names:
        retriever = make_text_retriever(name, chunks, aliases)
        for mode in modes:
            outcomes = run_questions(
                questions, retriever, mode=mode, landmark_ids=spec.landmark_ids, aliases=aliases, k=args.k
            )
            outcomes_by_run[(name, mode)] = outcomes
            results.append(evaluate_method(name, mode, questions, outcomes, args.k, chunks_by_id, documents))
        if predictions is not None:
            outcomes = run_questions(
                questions,
                retriever,
                mode="predicted",
                landmark_ids=spec.landmark_ids,
                k=args.k,
                predictions=predictions,
            )
            outcomes_by_run[(name, "predicted")] = outcomes
            results.append(
                evaluate_method(name, "predicted", questions, outcomes, args.k, chunks_by_id, documents)
            )
    baseline = names[0]
    for result in results:
        base_outcomes = outcomes_by_run.get((baseline, result["mode"]))
        if base_outcomes is not None and result["method"] != baseline:
            result[f"paired_vs_{baseline}"] = paired_comparison(
                questions, base_outcomes, outcomes_by_run[(result["method"], result["mode"])], args.k
            )
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "package_version": __version__,
        "git_commit": _git_commit(),
        "slice_id": spec.slice_id,
        "corpus": {
            "slice_id": meta.get("slice_id"),
            "built_at": meta.get("built_at"),
            "chunk_count": len(chunks),
            "chunks_sha256": _sha256(paths.corpus_dir / "chunks.jsonl"),
            "documents": [
                {"doc_id": d["doc_id"], "revision_id": d["revision_id"], "license": d["license"]}
                for d in meta.get("documents", [])
            ],
        },
        "question_set": {
            "path": str(args.questions),
            "sha256": question_set_digest(args.questions),
            "header": header,
            "questions": len(questions),
            "answerable": sum(1 for q in questions if q.expected == "answer"),
            "abstain": sum(1 for q in questions if q.expected == "abstain"),
            "by_category": _counts(q.category for q in questions),
        },
        "k": args.k,
        "retrievers": names,
        "modes": modes + (["predicted"] if predictions is not None else []),
        "predicted_condition": prediction_summary,
        "results": results,
    }
    out = args.out or (paths.artifacts_dir / "retrieval_eval.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    for result in results:
        recall = result[f"recall@{args.k}"]
        print(
            f"{result['method']:10} {result['mode']:10} recall@{args.k} {recall['mean']} {recall['ci95']} "
            f"mrr {result['mrr']['mean']} contamination {result['contamination_rate']} "
            f"false-abstain {result['false_abstentions']['count']}/{result['false_abstentions']['of']} "
            f"true-abstain {result['true_abstentions']['count']}/{result['true_abstentions']['of']} "
            f"p95 {result['latency_ms']['p95']} ms provenance {result['provenance']['valid_fraction']}"
            + _paired_summary(result.get(f"paired_vs_{names[0]}"), names[0], args.k)
        )
    print(f"written {out}")
    return EXIT_OK


def _paired_summary(paired: dict[str, Any] | None, baseline: str, k: int) -> str:
    if not paired:
        return ""
    difference = paired[f"recall@{k}_difference"]
    return (
        f" | vs {baseline}: +{paired[f'recall@{k}_wins']}/-{paired[f'recall@{k}_losses']} "
        f"diff {difference['mean']} {difference['ci95']}"
    )


def _predictions(
    settings: Settings, spec: Any, manifest: Path, split: str
) -> tuple[dict[str, list[str | None]], dict[str, Any]]:
    """Recognizer decisions for every admitted image of ``split`` whose landmark is in the slice: the
    predicted landmark id, or ``None`` for an abstention. The reserved holdout split is refused."""
    if split == Split.HOLDOUT.value:
        raise PipelineUnavailableError("the holdout split is reserved and is never scored")
    try:
        require_access([split])
    except ValueError as exc:  # an unknown split name, or the frozen test split (D-033)
        raise PipelineUnavailableError(str(exc)) from exc
    pipeline = build_pipeline(settings)
    store = make_store(settings)
    predictions: dict[str, list[str | None]] = {landmark_id: [] for landmark_id in spec.landmark_ids}
    counts = {"images": 0, "identified_correct": 0, "identified_wrong": 0, "unknown": 0}
    for record in read_manifest_records(manifest):
        if record.get("record_stage") != "admitted" or record.get("split") != split:
            continue
        landmark_id = record.get("landmark_id")
        if landmark_id not in predictions or not store.exists(record["image_id"]):
            continue
        decision, _hits = pipeline.identify(store.load(record["image_id"]))
        counts["images"] += 1
        if isinstance(decision, Identified):
            predicted = decision.top.landmark_id
            predictions[landmark_id].append(predicted)
            counts["identified_correct" if predicted == landmark_id else "identified_wrong"] += 1
        else:
            predictions[landmark_id].append(None)
            counts["unknown"] += 1
    return predictions, {
        "split": split,
        **counts,
        "per_landmark": {k: len(v) for k, v in predictions.items()},
    }


def _counts(values: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_commit() -> str | None:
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
