"""Answer audit commands (Milestone 8 correction): ``answer-audit-package`` writes the blind package a person
needs to audit the grounded answers (AC-10 to AC-12); ``answer-audit-score`` scores returned annotations and
refuses incomplete ones. Neither command produces a human judgement."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from eye_of_ra import __version__
from eye_of_ra.adapters.answer_set import AnswerSetError, answer_set_digest, load_answer_set
from eye_of_ra.adapters.embeddings_io import load_embeddings
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.adapters.source_snapshot import run_provenance
from eye_of_ra.application.answer_audit import (
    ANNOTATOR_FILES,
    ANSWER_COLUMNS,
    CLAIM_COLUMNS,
    DEFAULT_SEED,
    DELEGATED_PENDING,
    KEY_FILE,
    SECOND_ANNOTATOR_FILE,
    AuditIncompleteError,
    answer_template_rows,
    build_package,
    claim_template_rows,
    content_digest,
    handoff_markdown,
    initial_status,
    instructions_markdown,
    package_digest,
    review_sheet_markdown,
    score,
)
from eye_of_ra.application.answer_eval import anchor_examples
from eye_of_ra.application.fusion_eval import examples_from_records
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.answers import AnswerPolicy
from eye_of_ra.domain.records import Split
from eye_of_ra.interfaces.composition import PipelineUnavailableError, build_pipeline, slice_paths

EXIT_OK = 0
EXIT_INCOMPLETE = 1
EXIT_USAGE = 2
DEFAULT_ANSWER_SET = Path("data/corpus/eval/answers-0.1.0.json")
DEFAULT_PACKAGE_DIR = Path("reports/milestone_08_answer_audit")


def register(commands: Any, settings: Settings) -> None:
    package = commands.add_parser(
        "answer-audit-package", help="write the blind human-audit package for the grounded answers"
    )
    package.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    package.add_argument("--cases", type=Path, default=DEFAULT_ANSWER_SET, help="answer evaluation set JSON")
    package.add_argument("--out", type=Path, default=DEFAULT_PACKAGE_DIR, help="package directory")
    package.add_argument("--seed", default=DEFAULT_SEED, help="seed of the blind identifiers")
    package.add_argument(
        "--check",
        action="store_true",
        help="write nothing: report whether the package in --out still matches the current answers",
    )
    package.add_argument(
        "--force", action="store_true", help="rewrite a package for which annotations already exist"
    )
    package.set_defaults(handler=cmd_package)
    bundle = commands.add_parser(
        "answer-audit-bundle", help="copy the files an annotator receives to a folder (never the key)"
    )
    bundle.add_argument("--package", type=Path, default=DEFAULT_PACKAGE_DIR, help="package directory")
    bundle.add_argument("--out", type=Path, required=True, help="folder to hand to the annotator")
    bundle.add_argument(
        "--second-annotator", action="store_true", help="also copy the second annotator's sample list"
    )
    bundle.set_defaults(handler=cmd_bundle)
    scoring = commands.add_parser(
        "answer-audit-score", help="score completed answer-audit annotations (fails on incomplete ones)"
    )
    scoring.add_argument("--package", type=Path, default=DEFAULT_PACKAGE_DIR, help="package directory")
    scoring.add_argument("--answers", type=Path, required=True, help="first annotator's answer labels (CSV)")
    scoring.add_argument("--claims", type=Path, required=True, help="first annotator's claim labels (CSV)")
    scoring.add_argument("--second-answers", type=Path, default=None, help="second annotator's answers")
    scoring.add_argument("--second-claims", type=Path, default=None, help="second annotator's claims")
    scoring.add_argument(
        "--out", type=Path, default=None, help="result path (default: <package>/result.json)"
    )
    scoring.set_defaults(handler=cmd_score)


def cmd_package(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    try:
        answer_set = load_answer_set(args.cases)
        pipeline = build_pipeline(settings, answer_policy=AnswerPolicy.GROUNDED)
        cached = load_embeddings(paths.artifacts_dir / "embeddings", pipeline.model_id)
        records = read_manifest_records(paths.manifest)
        validation = examples_from_records(records, cached.as_mapping(), [Split.VAL], spec.landmark_ids)
    except (AnswerSetError, PipelineUnavailableError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    anchors = anchor_examples(pipeline, validation)
    package = build_package(pipeline, answer_set.cases, anchors, args.seed)
    out: Path = args.out
    if args.check:
        return _check(out, package_digest(package))
    if annotations_exist(out) and not args.force:
        print(
            f"error: {out} holds annotations or a result; refusing to overwrite a started audit "
            "(--force rewrites the package and keeps those files)",
            file=sys.stderr,
        )
        return EXIT_USAGE
    out.mkdir(parents=True, exist_ok=True)
    _write_text(out / "README.md", instructions_markdown(package))
    _write_text(out / "HANDOFF.md", handoff_markdown(package))
    _write_text(out / "REVIEW_SHEET.md", review_sheet_markdown(package))
    _write_jsonl(out / "items.jsonl", package.items)
    _write_jsonl(out / "evidence.jsonl", package.evidence)
    _write_csv(out / "answer_annotation_template.csv", ANSWER_COLUMNS, answer_template_rows(package))
    _write_csv(out / "claim_annotation_template.csv", CLAIM_COLUMNS, claim_template_rows(package))
    _write_csv(
        out / "second_annotator_sample.csv",
        ("audit_id",),
        [{"audit_id": audit_id} for audit_id in package.second_annotator_ids],
    )
    _write_json(out / "key.json", package.key)
    status = initial_status(
        package,
        prepared_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        package_version=__version__,
        provenance=run_provenance(Path()),
        slice_id=spec.slice_id,
        answer_set={"path": args.cases.as_posix(), "sha256": answer_set_digest(args.cases)},
        answer_policy=pipeline.answer_policy.value,
        seed=args.seed,
    )
    _write_json(out / "audit_status.json", status)
    print(
        f"answer audit package: {out} ({len(package.items)} answers, {len(package.claim_ids)} quoted "
        f"statements, {len(package.second_annotator_ids)} answers for a second annotator)"
    )
    print(f"status: package prepared; human audit {DELEGATED_PENDING} (no human judgement exists)")
    return EXIT_OK


def annotations_exist(directory: Path) -> bool:
    """Whether people have started work in a package directory: a result, or any file under
    ``annotations/``. Such a package is never overwritten silently."""
    annotations = directory / "annotations"
    return (directory / "result.json").exists() or (annotations.is_dir() and any(annotations.iterdir()))


def _check(directory: Path, digest: str) -> int:
    """Compare a written package with what the current pipeline would write."""
    try:
        status = json.loads((directory / "audit_status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: no readable audit package in {directory}: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if status.get("content_sha256") != digest:
        print(f"STALE: the answers have changed since {directory} was written; regenerate the package")
        return EXIT_INCOMPLETE
    print(f"CURRENT: {directory} matches the current answers ({digest[:12]}); audit {DELEGATED_PENDING}")
    return EXIT_OK


def cmd_bundle(args: argparse.Namespace, settings: Settings) -> int:
    """Write the annotator's files, and only those, after checking that the package is the one its status
    describes. The key is never copied, and the bundle may not be written into the package itself."""
    package: Path = args.package
    out: Path = args.out
    try:
        status = json.loads((package / "audit_status.json").read_text(encoding="utf-8"))
        items = _read_jsonl(package / "items.jsonl")
        evidence = _read_jsonl(package / "evidence.jsonl")
    except (OSError, ValueError) as exc:
        print(f"error: no readable audit package in {package}: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if content_digest(items, evidence) != status.get("content_sha256"):
        print(f"error: {package} does not match its content hash; regenerate it first", file=sys.stderr)
        return EXIT_INCOMPLETE
    if out.resolve() == package.resolve() or package.resolve() in out.resolve().parents:
        print("error: write the bundle outside the package folder, which holds the key", file=sys.stderr)
        return EXIT_USAGE
    names = [*ANNOTATOR_FILES, *([SECOND_ANNOTATOR_FILE] if args.second_annotator else [])]
    out.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copyfile(package / name, out / name)
    if (out / KEY_FILE).exists():
        print(
            f"error: {out} already holds {KEY_FILE}; remove it before handing the folder over",
            file=sys.stderr,
        )
        return EXIT_INCOMPLETE
    print(
        f"annotator bundle: {out} ({len(names)} files; {KEY_FILE} withheld; "
        f"content {status['content_sha256'][:12]})"
    )
    return EXIT_OK


def cmd_score(args: argparse.Namespace, settings: Settings) -> int:
    package: Path = args.package
    try:
        items = _read_jsonl(package / "items.jsonl")
        key = json.loads((package / "key.json").read_text(encoding="utf-8"))
        sample = [row["audit_id"] for row in _read_csv(package / "second_annotator_sample.csv")]
        answers, claims = _read_csv(args.answers), _read_csv(args.claims)
        second_answers = _read_csv(args.second_answers) if args.second_answers else []
        second_claims = _read_csv(args.second_claims) if args.second_claims else []
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    try:
        result = score(items, key, answers, claims, second_answers, second_claims, sample)
    except AuditIncompleteError as exc:
        print(f"audit not scored: {exc}", file=sys.stderr)
        return EXIT_INCOMPLETE
    result["scored_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    result["state"] = {
        "package_prepared": True,
        "audit_started": True,
        "audit_completed": True,
        "agreement_measured": result["inter_annotator"] is not None,
    }
    out = args.out or package / "result.json"
    _write_json(out, result)
    support = result["claim_support_ac10"]
    print(
        f"claim support (AC-10): {support['supported']}/{support['n']} "
        f"on {result['answers_audited']} answers; met: {support['met']}"
    )
    print(f"agreement measured: {result['state']['agreement_measured']}; result: {out}")
    return EXIT_OK


def _write_text(path: Path, text: str) -> None:
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8", newline="\n")


def _write_json(path: Path, data: Any) -> None:
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _write_jsonl(path: Path, rows: Sequence[Any]) -> None:
    _write_text(path, "\n".join(json.dumps(row, ensure_ascii=False) for row in rows))


def _write_csv(path: Path, columns: Sequence[str], rows: Sequence[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
