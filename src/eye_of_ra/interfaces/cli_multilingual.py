"""Command of tourism product T2: ``evaluate-multilingual`` runs the development cases of questions in
English, French, Spanish and Arabic through the interpreter and the grounded pipeline and writes a report with
every result per language. Development data only: the validation split for the fixed photograph of each
landmark, the validation and calibration splits for the unknown-photograph suite; never ``test`` or
``holdout``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from eye_of_ra import __version__
from eye_of_ra.adapters.embeddings_io import load_embeddings
from eye_of_ra.adapters.evaluation_inputs import file_sha256
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.question_lexicon import LexiconFileError, read_question_cases
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.answer_eval import anchor_examples
from eye_of_ra.application.fusion_eval import FusionExample, examples_from_records
from eye_of_ra.application.multilingual import interpreter_for
from eye_of_ra.application.multilingual_eval import (
    Runner,
    evaluate_answers,
    evaluate_reading,
    evaluate_unknown,
    unknown_questions,
)
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.question_language import check_lexicon
from eye_of_ra.domain.records import Split
from eye_of_ra.interfaces.api import API_CONTRACT_VERSION
from eye_of_ra.interfaces.cli_provenance import evaluation_provenance
from eye_of_ra.interfaces.composition import (
    PipelineUnavailableError,
    build_pipeline,
    load_question_lexicon,
    slice_paths,
)

EXIT_OK = 0
EXIT_USAGE = 2
DEFAULT_CASES = Path("data/corpus/eval/multilingual-0.2.0.json")
UNKNOWN_GROUP = "sph-built-plain"
"""The group whose question every development photograph is asked in each language."""
ALLOWED_SPLITS = (Split.VAL, Split.CALIB)


ENGLISH_BASELINE = (
    "English questions are used exactly as asked (locale en, or no locale): the per_language.en results "
    "of 'answers' and 'reading' are the baseline every other language is compared with. That the English "
    "pipeline itself is unchanged by T2 is shown by the test suite, not here."
)
LIMITATIONS = (
    "The cases are development fixtures written by the agent that built the interpreter, not by native "
    "speakers: they test behaviour, not how well real visitors' questions are understood.",
    "Answers in every language are English quotations; no French, Spanish or Arabic source exists.",
    "There are no gold passages for these cases: Recall@5 is not measured; agreement with the English "
    "question of each group is reported instead.",
    "One validation photograph per landmark answers the grouped cases; the unknown suite uses the "
    "development splits only.",
    "No fluent reader has reviewed the lexicon or the catalogs (every language is draft).",
)


def register(commands: Any, settings: Settings) -> None:
    evaluate = commands.add_parser(
        "evaluate-multilingual",
        help="evaluate questions in English, French, Spanish and Arabic on the development cases",
    )
    evaluate.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    evaluate.add_argument("--cases", type=Path, default=DEFAULT_CASES, help="multilingual case file")
    evaluate.add_argument("--splits", default="val,calib", help="development splits of the unknown suite")
    evaluate.add_argument("--out", type=Path, required=True, help="report path (a new file)")
    evaluate.set_defaults(handler=cmd_evaluate_multilingual)


def _runner(pipeline: SlicePipeline, example: FusionExample) -> Runner:
    return lambda question: pipeline.answer_embedding(example.vector, question)


def cmd_evaluate_multilingual(args: argparse.Namespace, settings: Settings) -> int:
    if args.out.exists():
        print(f"error: {args.out} exists; reports are never overwritten", file=sys.stderr)
        return EXIT_USAGE
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    try:
        splits = [Split(name.strip()) for name in args.splits.split(",") if name.strip()]
        header, cases = read_question_cases(args.cases)
        lexicon = load_question_lexicon(settings)
    except (ValueError, LexiconFileError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if not splits or any(split not in ALLOWED_SPLITS for split in splits):
        print("error: only the val and calib splits may be used", file=sys.stderr)
        return EXIT_USAGE
    issues = check_lexicon(lexicon, spec.landmark_ids)
    if issues:
        print("error: " + "; ".join(issue.render() for issue in issues), file=sys.stderr)
        return EXIT_USAGE
    try:
        pipeline = build_pipeline(settings)
        cached = load_embeddings(paths.artifacts_dir / "embeddings", pipeline.model_id)
        records = read_manifest_records(paths.manifest)
        validation = examples_from_records(records, cached.as_mapping(), [Split.VAL], spec.landmark_ids)
        examples = examples_from_records(records, cached.as_mapping(), splits, spec.landmark_ids)
    except (PipelineUnavailableError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    interpreter = interpreter_for(pipeline, lexicon)
    anchors = anchor_examples(pipeline, validation)
    runners = {landmark_id: _runner(pipeline, example) for landmark_id, example in anchors.items()}
    names = sorted(
        {
            name
            for landmark in pipeline.registry.landmarks
            if landmark.id in spec.landmark_ids
            for name in (landmark.name_en, landmark.name_ar)
        }
    )
    started = time.perf_counter()
    report: dict[str, Any] = {
        "reading": evaluate_reading(interpreter, cases),
        "answers": evaluate_answers(interpreter, cases, runners.get),
        "unknown": evaluate_unknown(
            interpreter,
            unknown_questions(cases, UNKNOWN_GROUP),
            [_runner(pipeline, example) for example in examples],
            names,
        ),
    }
    report["evaluation_seconds"] = round(time.perf_counter() - started, 1)
    report.update(
        {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "package_version": __version__,
            "provenance": evaluation_provenance(settings, spec, args.cases),
            "slice_id": spec.slice_id,
            "dataset_version": spec.dataset_version,
            "splits": [split.value for split in splits],
            "anchors": {landmark_id: example.image_id for landmark_id, example in sorted(anchors.items())},
            "encoder": pipeline.model_id,
            "cases": {
                "path": args.cases.as_posix(),
                "version": header.get("version"),
                "sha256": file_sha256(args.cases),
                "count": len(cases),
                "method": header.get("method"),
            },
            "lexicon": {
                "path": settings.question_lexicon_path.as_posix(),
                "version": lexicon.version,
                "sha256": file_sha256(settings.question_lexicon_path),
                "review": {locale.value: item.review for locale, item in lexicon.locales.items()},
            },
            "contract_version": API_CONTRACT_VERSION,
            "command": {
                "name": "evaluate-multilingual",
                "arguments": {
                    "spec": args.spec.as_posix(),
                    "cases": args.cases.as_posix(),
                    "splits": [split.value for split in splits],
                    "out": args.out.as_posix(),
                },
                "configuration": {
                    "answer_policy": settings.answer_policy,
                    "text_retriever": settings.text_retriever,
                    "text_evidence_k": settings.text_evidence_k,
                    "max_answer_claims": settings.max_answer_claims,
                    "unknown_suite_group": UNKNOWN_GROUP,
                },
            },
            "english_baseline": {
                "what": ENGLISH_BASELINE,
                "reading": report["reading"].get("en"),
                "answers": report["answers"]["per_language"].get("en"),
            },
            "limitations": list(LIMITATIONS),
            "note": (
                "Development evaluation of tourism product T2 on agent-authored cases: not native-speaker "
                "validation and not research acceptance evidence. Results are per language and never pooled. "
                "The frozen test split and the reserved holdout are not read."
            ),
        }
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    for locale, summary in report["answers"]["per_language"].items():
        reading = report["reading"][locale]
        print(
            f"{locale}: read as expected {reading['as_expected']}/{reading['cases']}; "
            f"supported answered {summary['supported_answered']}/{summary['supported_cases']}; "
            f"same citations as English {summary['same_citations_as_english']['true']}/"
            f"{summary['same_citations_as_english']['cases']}"
        )
    print(f"wrote {args.out}")
    return EXIT_OK
