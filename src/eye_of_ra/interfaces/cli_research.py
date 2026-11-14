"""Research commands for Milestone 5: embedding cache, recognizer and abstention benchmark, Gate B report and
the human label-audit package. Each command wires adapters into one use case and writes its full output to a
file under the slice's manifest or artifacts directory."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from eye_of_ra.adapters.contact_sheets import write_contact_sheets
from eye_of_ra.adapters.embeddings_io import (
    embedding_stem,
    list_embedding_model_ids,
    load_embeddings,
    save_embeddings,
)
from eye_of_ra.adapters.manifest_io import (
    MANIFEST_SHA256_FILE,
    read_manifest_lines,
    read_manifest_records,
    write_manifest,
)
from eye_of_ra.adapters.recognizers import make_recognizer
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.schema_checker import JsonSchemaChecker
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.audit import (
    answer_template,
    answers_by_image_id,
    apply_disputes,
    audit_sample,
    instructions_markdown,
)
from eye_of_ra.application.benchmark import DEFAULT_FRR_TARGET, DEFAULT_RULES, Candidate, run_benchmark
from eye_of_ra.application.embed import embed_records
from eye_of_ra.application.gate_b import concentration_by_identity, gate_b_report
from eye_of_ra.application.validate_manifest import validate_manifest
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.agreement import agreement_report
from eye_of_ra.domain.scoring import ScoreRule
from eye_of_ra.interfaces.composition import SlicePaths, make_store, slice_paths

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
DEFAULT_RECOGNIZERS = "nearest_neighbour,prototype,top3_mean,linear_probe"


def register(commands: Any, settings: Settings) -> None:
    def add(name: str, help_text: str, handler: Any) -> argparse.ArgumentParser:
        parser: argparse.ArgumentParser = commands.add_parser(name, help=help_text)
        parser.add_argument(
            "--spec", type=Path, default=settings.slice_spec_path, help="slice specification JSON"
        )
        parser.set_defaults(handler=handler)
        return parser

    embed = add("embed-splits", "embed every admitted image once with one encoder (cached)", cmd_embed)
    embed.add_argument("--encoder", default=None, help="timm model name (default: settings)")
    embed.add_argument(
        "--image-size", type=int, default=None, help="input size in pixels (default: settings)"
    )
    embed.add_argument(
        "--refresh", action="store_true", help="re-encode every image instead of reusing the cache"
    )

    bench = add("benchmark", "compare recognizers and abstention rules on cached embeddings", cmd_benchmark)
    bench.add_argument("--phase", choices=("select", "final"), default="select")
    bench.add_argument(
        "--encoders", default=None, help="comma-separated embedding model ids (default: all cached)"
    )
    bench.add_argument("--recognizers", default=DEFAULT_RECOGNIZERS, help="comma-separated recognizer names")
    bench.add_argument("--rules", default=None, help="comma-separated score rules (default: all)")
    bench.add_argument("--frr-target", type=float, default=DEFAULT_FRR_TARGET)
    bench.add_argument(
        "--final-candidates",
        default=None,
        help="semicolon-separated 'encoder | recognizer | rule' triples evaluated on the frozen test split",
    )
    bench.add_argument("--out", type=Path, default=None, help="write the benchmark JSON here")

    gate = add("gate-b", "Gate B readiness report for the slice's dataset version", cmd_gate_b)
    gate.add_argument("--out", type=Path, default=None, help="write the report JSON here")

    package = add(
        "audit-package",
        "blind contact sheets, answer template and instructions for a human audit",
        cmd_audit_package,
    )
    package.add_argument("--seed", type=int, default=None, help="sampling seed (default: the slice seed)")

    agreement = add(
        "audit-agreement",
        "agreement between the human audit answers and the stored labels",
        cmd_audit_agreement,
    )
    agreement.add_argument("--answers", type=Path, required=True, help="the labeller's filled answers JSON")
    agreement.add_argument(
        "--apply", action="store_true", help="mark disagreeing records disputed in the manifest"
    )


def _context(args: argparse.Namespace, settings: Settings) -> tuple[Any, SlicePaths, Any]:
    spec = load_slice_spec(args.spec)
    return spec, slice_paths(settings, spec), load_registry(settings.registry_path)


def _manifest_digest(paths: SlicePaths) -> str | None:
    digest_file = paths.manifest_dir / MANIFEST_SHA256_FILE
    return digest_file.read_text(encoding="utf-8").split()[0] if digest_file.exists() else None


def cmd_embed(args: argparse.Namespace, settings: Settings) -> int:
    from eye_of_ra.adapters.timm_encoder import TimmEncoder  # noqa: PLC0415 - torch import deferred to use

    _spec, paths, _registry = _context(args, settings)
    model = args.encoder or settings.encoder_model
    # The pinned commit is the configured encoder's; another encoder named for a benchmark has none.
    revision = settings.encoder_revision if model == settings.encoder_model else None
    encoder = TimmEncoder(model, args.image_size or settings.encoder_image_size, revision=revision)
    out_dir = paths.artifacts_dir / "embeddings"
    known: dict[str, tuple[float, ...]] = {}
    if not args.refresh and (out_dir / f"{embedding_stem(encoder.model_id)}.json").exists():
        known = load_embeddings(out_dir, encoder.model_id).as_mapping()
    result = embed_records(read_manifest_records(paths.manifest), make_store(settings), encoder, known)
    if not result.vectors:
        print("error: no admitted images with stored files", file=sys.stderr)
        return EXIT_FAILED
    save_embeddings(out_dir, result)
    asset = encoder.asset()
    summary = {
        "model_id": result.model_id,
        "count": len(result.image_ids),
        "reused_from_cache": len(known),
        "dimension": len(result.vectors[0]),
        "seconds_per_image": result.seconds_per_image,
        "missing_files": len(result.missing_files),
        "weights": {"repo_id": asset.repo_id, "filename": asset.filename, "sha256": asset.sha256},
    }
    (out_dir / f"{embedding_stem(result.model_id)}.asset.json").write_text(
        json.dumps(summary, indent=1), encoding="utf-8"
    )
    print(json.dumps(summary, indent=1))
    return EXIT_OK


def _parse_candidates(text: str | None) -> list[Candidate]:
    candidates: list[Candidate] = []
    for item in (text or "").split(";"):
        if not item.strip():
            continue
        parts = [part.strip() for part in item.split("|")]
        if len(parts) != 3:  # noqa: PLR2004 - encoder | recognizer | rule
            raise ValueError(f"candidate must be 'encoder | recognizer | rule': {item!r}")
        candidates.append(Candidate(parts[0], parts[1], ScoreRule(parts[2])))
    return candidates


def cmd_benchmark(args: argparse.Namespace, settings: Settings) -> int:
    spec, paths, registry = _context(args, settings)
    embedding_dir = paths.artifacts_dir / "embeddings"
    model_ids = args.encoders.split(",") if args.encoders else list_embedding_model_ids(embedding_dir)
    if not model_ids:
        print("error: no cached embeddings; run embed-splits first", file=sys.stderr)
        return EXIT_FAILED
    embeddings = {model_id: load_embeddings(embedding_dir, model_id) for model_id in model_ids}
    rules = tuple(ScoreRule(rule) for rule in args.rules.split(",")) if args.rules else DEFAULT_RULES
    final = args.phase == "final"
    candidates = _parse_candidates(args.final_candidates) if final else []
    if final:
        print(
            "error: the final phase scored the frozen test split (Milestone 5). Since Milestone 9 the test "
            "split is scored only by the preregistered Gate 3 batch, once (gate3-evaluate, D-033).",
            file=sys.stderr,
        )
        return EXIT_USAGE
    if final and not candidates:  # pragma: no cover - kept for the record of the Milestone 5 path
        print("error: --final-candidates is required for the final phase", file=sys.stderr)
        return EXIT_USAGE
    sites = {landmark.id: landmark.site_id for landmark in registry.landmarks}
    results = run_benchmark(
        read_manifest_records(paths.manifest),
        embeddings,
        make_recognizer,
        args.recognizers.split(","),
        spec.landmark_ids,
        sites,
        rules=rules,
        frr_target=args.frr_target,
        final=final,
        final_candidates=candidates,
    )
    results["dataset"] = {
        "slice_id": spec.slice_id,
        "dataset_version": spec.dataset_version,
        "split_version": spec.split_version,
        "manifest_sha256": _manifest_digest(paths),
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    out = args.out or (paths.artifacts_dir / f"benchmark_{args.phase}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    _print_benchmark_table(results, final)
    print(f"written {out}")
    return EXIT_OK


def _fmt(value: float | None) -> str:
    return "  n/a" if value is None else f"{value:5.3f}"


def _print_benchmark_table(results: dict[str, Any], final: bool) -> None:
    header = "candidate | val macroF1 | calib FRR | calib nearFAR | calib farFAR | calib nearAUROC"
    if final:
        header += " | test FRR | test nearFAR | test farFAR | test acc(all)"
    print(header)
    for key, entry in results["candidates"].items():
        calib = entry["calib"]
        row = (
            f"{key} | {_fmt(entry['val']['macro_f1'])} | {_fmt(calib['false_rejection_rate'])} | "
            f"{_fmt(calib['near_ood']['false_acceptance_rate'])} | "
            f"{_fmt(calib['far_ood']['false_acceptance_rate'])} | "
            f"{_fmt(calib['near_ood']['auroc_vs_known'])}"
        )
        if final:
            test = entry["test"]
            row += (
                f" | {_fmt(test['false_rejection_rate'])} | "
                f"{_fmt(test['near_ood']['false_acceptance_rate'])} | "
                f"{_fmt(test['far_ood']['false_acceptance_rate'])} | {_fmt(test['accuracy_all_known'])}"
            )
        print(row)
    if "selection" in results:
        print(f"selected (pre-registered rule): {results['selection']['selected']}")


def cmd_gate_b(args: argparse.Namespace, settings: Settings) -> int:
    spec, paths, registry = _context(args, settings)
    records = read_manifest_records(paths.manifest)
    validation = validate_manifest(
        read_manifest_lines(paths.manifest), registry, JsonSchemaChecker(settings.manifest_schema_path)
    )
    split_report_path = paths.manifest_dir / "split_report.json"
    split_report = (
        json.loads(split_report_path.read_text(encoding="utf-8")) if split_report_path.exists() else {}
    )
    agreement_path = paths.manifest_dir / "audit" / "agreement.json"
    agreement = json.loads(agreement_path.read_text(encoding="utf-8")) if agreement_path.exists() else None
    report = gate_b_report(
        records,
        spec,
        validation_ok=validation.ok,
        issue_codes=Counter(issue.code for issue in validation.issues),
        agreement=agreement,
        dataset_card_present=(paths.manifest_dir / "DATASET_CARD.md").exists(),
        near_duplicates_excluded=split_report.get("near_duplicates_excluded"),
    )
    report["concentration"] = concentration_by_identity(records)
    report["manifest_sha256"] = _manifest_digest(paths)
    out = args.out or (paths.manifest_dir / "gate_b_report.json")
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    for gap in report["gaps"]:
        print(f"gap: {gap}")
    print(f"GATE B: {'PASS' if report['passes'] else 'NOT MET'} ({len(report['gaps'])} gaps); written {out}")
    return EXIT_OK


def cmd_audit_package(args: argparse.Namespace, settings: Settings) -> int:
    spec, paths, registry = _context(args, settings)
    records = read_manifest_records(paths.manifest)
    seed = args.seed if args.seed is not None else spec.seed
    sample = audit_sample(records, seed)
    if not sample:
        print("error: no admitted records to sample", file=sys.stderr)
        return EXIT_FAILED
    by_id = {record["image_id"]: record for record in records if record.get("image_id")}
    blind = [dict(by_id[row["image_id"]], audit_caption=" ") for row in sample]
    sheet_dir = paths.artifacts_dir / "audit"
    sheets = write_contact_sheets(blind, make_store(settings), sheet_dir, caption_key="audit_caption")
    audit_dir = paths.manifest_dir / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    key = {
        "slice_id": spec.slice_id,
        "dataset_version": spec.dataset_version,
        "seed": seed,
        "generated": time.strftime("%Y-%m-%d"),
        "note": "First reviewer's labels per sheet number. For the agreement computation only; the human "
        "labeller must not read this file.",
        "rows": sample,
    }
    (audit_dir / "sample_key.json").write_text(
        json.dumps(key, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (audit_dir / "answers_template.json").write_text(
        json.dumps(answer_template(sample), indent=1), encoding="utf-8"
    )
    (audit_dir / "INSTRUCTIONS.md").write_text(
        instructions_markdown(spec, registry, len(sample)), encoding="utf-8"
    )
    strata = Counter(row["stratum"] for row in sample)
    print(
        f"{len(sample)} images on {len(sheets)} blind sheets in {sheet_dir}; key, template and instructions "
        f"in {audit_dir}; strata {dict(sorted(strata.items()))}; status: PENDING human labelling"
    )
    return EXIT_OK


def cmd_audit_agreement(args: argparse.Namespace, settings: Settings) -> int:
    _spec, paths, _registry = _context(args, settings)
    audit_dir = paths.manifest_dir / "audit"
    key_path = audit_dir / "sample_key.json"
    if not key_path.exists():
        print("error: no audit package; run audit-package first", file=sys.stderr)
        return EXIT_FAILED
    key = json.loads(key_path.read_text(encoding="utf-8"))["rows"]
    answers = json.loads(args.answers.read_text(encoding="utf-8"))
    if not str(answers.get("labeler") or "").strip():
        print("error: the answers file names no labeler; a real person must fill it in", file=sys.stderr)
        return EXIT_USAGE
    report = agreement_report(key, answers_by_image_id(key, answers))
    payload = {
        **report.to_dict(),
        "labeler": answers.get("labeler"),
        "labeled_at": answers.get("labeled_at"),
        "computed": time.strftime("%Y-%m-%d"),
    }
    (audit_dir / "agreement.json").write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    disputed = 0
    if args.apply:
        records = read_manifest_records(paths.manifest)
        disputed = apply_disputes(records, report)
        write_manifest(paths.manifest, records)
    status = {True: "PASS", False: "FAIL", None: "UNDEFINED"}[report.passes]
    print(
        f"items {report.items}; kappa {report.kappa}; agreement {report.percent_agreement}; "
        f"disagreements {len(report.disagreements)}; unanswered {len(report.unanswered)}; "
        f"disputed marked {disputed}; audit {status}"
    )
    return EXIT_OK if report.passes else EXIT_FAILED
