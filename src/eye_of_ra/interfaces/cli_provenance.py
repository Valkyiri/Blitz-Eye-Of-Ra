"""Provenance commands. Two fingerprints are kept strictly apart:

- ``source-snapshot``: **which code** is on disk (``src``, ``tests``, dependency definitions), tracked or not;
- ``evaluation-inputs``: **which data** an evaluation reads: the repository inputs (registry, slice
  specifications, manifests and checksum sidecars, text corpus, source catalogue, evaluation sets), the
  machine-local build artifacts (gallery, calibration, embedding cache) and the models by identifier.

Each command records a manifest with per-file hashes (``--out``) or compares the current state with a
recorded one (``--check``). ``evaluation-inputs --evaluation`` also states how the inputs relate to an
evaluation report that was written earlier, using the identifiers that report recorded itself.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from eye_of_ra.adapters.embeddings_io import embedding_stem
from eye_of_ra.adapters.evaluation_inputs import (
    ARTIFACTS,
    REPOSITORY,
    InputGroup,
    compare_inputs,
    file_hashes,
    file_sha256,
    fingerprint_inputs,
    label,
    summary,
)
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.adapters.source_snapshot import LINE_ENDINGS_ONLY, compare, run_provenance, take_snapshot
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.slice import SliceSpec
from eye_of_ra.interfaces.composition import slice_paths

EXIT_OK = 0
EXIT_DIFFERENT = 1
EXIT_USAGE = 2
MAX_DIFFERENCES_SHOWN: Final = 20
DEFAULT_ANSWER_SET: Final = Path("data/corpus/eval/answers-0.1.0.json")
DEFAULT_QUESTION_SET: Final = Path("data/corpus/eval/questions-0.1.0.json")
GALLERY_FILES: Final = ("gallery_build.json", "gallery_meta.json", "gallery_vectors.npy")
EMBEDDING_SUFFIXES: Final = (".npy", ".json", ".asset.json")
VOLATILE_REPORT_FIELDS: Final = (
    "generated_at",
    "git_commit",
    "provenance",
    "evaluation_seconds",
    "latency_ms",
    "reproduces",
)
"""Top-level fields of an evaluation report that differ between two runs on the same code and inputs."""


def register(commands: Any, settings: Settings) -> None:
    snapshot = commands.add_parser(
        "source-snapshot",
        help="fingerprint the source and test files as they are on disk, tracked or not (the code)",
    )
    snapshot.add_argument("--out", type=Path, default=None, help="write the manifest with every file's hash")
    snapshot.add_argument(
        "--check", type=Path, default=None, help="compare the current tree with a recorded manifest"
    )
    snapshot.set_defaults(handler=cmd_source_snapshot)
    inputs = commands.add_parser(
        "evaluation-inputs",
        help="fingerprint the data an evaluation reads: repository inputs, build artifacts, models",
    )
    inputs.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    inputs.add_argument("--cases", type=Path, default=DEFAULT_ANSWER_SET, help="answer evaluation set JSON")
    inputs.add_argument("--out", type=Path, default=None, help="write the manifest with every file's hash")
    inputs.add_argument(
        "--check", type=Path, default=None, help="compare the current inputs with a recorded manifest"
    )
    inputs.add_argument(
        "--evaluation",
        type=Path,
        default=None,
        help="an evaluation report written earlier: record how the current inputs relate to it",
    )
    inputs.set_defaults(handler=cmd_evaluation_inputs)


# --- the code -----------------------------------------------------------------------------------------------


def cmd_source_snapshot(args: argparse.Namespace, settings: Settings) -> int:
    """Record, or check, exactly which source is on disk. A report made from an uncommitted tree names
    only its base commit; this fingerprint is what identifies the code that ran."""
    root = Path()
    current = take_snapshot(root)
    if args.check is not None:
        recorded = _read_json(args.check)
        if recorded is None:
            print(f"error: no readable manifest at {args.check}", file=sys.stderr)
            return EXIT_USAGE
        return _report_differences(compare(recorded, current, root), args.check, f"source {current.sha256}")
    provenance = run_provenance(root)
    print(f"source snapshot: {current.sha256} ({len(current.files)} files under {', '.join(current.paths)})")
    print(
        f"base commit: {provenance['base_commit']}; "
        f"source matches it: {provenance['source_matches_base_commit']}"
    )
    if args.out is not None:
        document = {
            "recorded_at": _now(),
            "base_commit": provenance["base_commit"],
            "source_matches_base_commit": provenance["source_matches_base_commit"],
            "note": provenance["note"],
            **current.manifest(),
        }
        _write_json(args.out, document)
        print(f"manifest: {args.out}")
    return EXIT_OK


# --- the data -----------------------------------------------------------------------------------------------


def collect_evaluation_inputs(settings: Settings, spec: SliceSpec, cases: Path) -> dict[str, Any]:
    """The input manifest of an answer evaluation of ``spec``: every repository input and build artifact it
    reads, the models by identifier, and the consistency checks between them."""
    root = Path()
    paths = slice_paths(settings, spec)
    calibration = _read_json(paths.calibration) or {}
    build = _read_json(paths.gallery_dir / GALLERY_FILES[0]) or {}
    model_id = calibration.get("encoder") or build.get("model_id")
    embeddings = paths.artifacts_dir / "embeddings"
    stem = embedding_stem(str(model_id)) if model_id else None
    cache = tuple(embeddings / f"{stem}{suffix}" for suffix in EMBEDDING_SUFFIXES) if stem else ()
    asset = (_read_json(embeddings / f"{stem}.asset.json") if stem else None) or {}
    manifests = tuple(sorted(settings.manifests_dir.glob("*/manifest.jsonl")))
    sidecars = tuple((manifest, manifest.with_name("MANIFEST_SHA256")) for manifest in manifests)
    corpus = tuple(sorted(item for item in paths.corpus_dir.glob("*") if item.is_file()))
    groups = (
        InputGroup("registry", "The landmark registry.", REPOSITORY, (settings.registry_path,)),
        InputGroup(
            "slice_specifications",
            "Slice specifications: the active one and the dataset versions it extends.",
            REPOSITORY,
            tuple(sorted(settings.slice_spec_path.parent.glob("*.json"))),
        ),
        InputGroup(
            "manifests",
            "Dataset manifests with their checksum sidecars (every dataset version).",
            REPOSITORY,
            tuple(item for pair in sidecars for item in pair),
            sidecars,
        ),
        InputGroup(
            "text_corpus", "The slice's text corpus: chunks, corpus metadata, aliases.", REPOSITORY, corpus
        ),
        InputGroup(
            "source_catalogue",
            "The catalogue of text sources.",
            REPOSITORY,
            (settings.corpus_sources_path,),
        ),
        InputGroup(
            "evaluation_sets",
            "Evaluation sets: the retrieval question set and the answer set (questions and gold).",
            REPOSITORY,
            tuple(dict.fromkeys((DEFAULT_QUESTION_SET, cases))),
        ),
        InputGroup(
            "gallery",
            "The reference gallery index built from the gallery split.",
            ARTIFACTS,
            tuple(paths.gallery_dir / name for name in GALLERY_FILES),
        ),
        InputGroup("calibration", "The fitted abstention policy.", ARTIFACTS, (paths.calibration,)),
        InputGroup(
            "embedding_cache",
            "Cached embeddings of the slice images under the calibrated encoder.",
            ARTIFACTS,
            cache,
        ),
    )
    weights = build.get("weights") or asset.get("weights")
    models = (
        {
            "component": "image encoder",
            "model_id": model_id,
            "weights": weights,
            "hashed_here": False,
            "identified_by": (
                "The model identifier and the weights checksum that the gallery build and the embedding "
                "cache recorded when they were made (gallery_build.json, <encoder>.asset.json)."
            ),
        },
        {
            "component": "text retriever",
            "model_id": settings.text_retriever,
            "weights": None,
            "hashed_here": False,
            "identified_by": "A lexical retriever built in memory from the text corpus; no model file.",
        },
    )
    encoders = [calibration.get("encoder"), build.get("model_id"), asset.get("model_id")]
    fitted_on = (calibration.get("dataset") or {}).get("manifest_sha256")
    active = file_sha256(paths.manifest) if paths.manifest.is_file() else None
    checks = (
        {
            "check": "the calibration was fitted on the active manifest",
            "ok": fitted_on is not None and fitted_on == active,
            "detail": f"calibration {fitted_on}, manifest {active}",
        },
        {
            "check": "gallery, embedding cache and calibration name one encoder",
            "ok": None not in encoders and len(set(encoders)) == 1,
            "detail": f"{encoders}",
        },
        {
            "check": "gallery and embedding cache record the same weights checksum",
            "ok": bool(build.get("weights")) and build.get("weights") == asset.get("weights"),
            "detail": f"{(build.get('weights') or {}).get('sha256')}",
        },
    )
    return fingerprint_inputs(root, groups, models, checks)


def evaluation_provenance(settings: Settings, spec: SliceSpec, cases: Path) -> dict[str, Any]:
    """What an evaluation report embeds when it is written: the base commit, the source snapshot (the code)
    and, separately, the fingerprints of the evaluation inputs (the data)."""
    return {
        **run_provenance(Path()),
        "evaluation_inputs": summary(collect_evaluation_inputs(settings, spec, cases)),
    }


def relation_to_evaluation(
    manifest: Mapping[str, Any], report_path: Path, settings: Settings, spec: SliceSpec
) -> dict[str, Any]:
    """How the inputs fingerprinted now relate to an evaluation written earlier. The evaluation recorded a
    few identifiers of its inputs itself (answer set hash, manifest hash, calibration time, encoder, slice);
    each is compared with the current inputs, and build artifacts modified after the evaluation are listed.
    Agreement shows consistency; it is not a fingerprint taken while the evaluation ran."""
    root = Path()
    report = _read_json(report_path) or {}
    paths = slice_paths(settings, spec)
    files = file_hashes(manifest)
    calibration = _read_json(paths.calibration) or {}
    policies: Mapping[str, Mapping[str, Any]] = report.get("policy") or {}
    answer_set = report.get("answer_set") or {}
    answers_name = Path(str(answer_set.get("path", "")).replace("\\\\", "/").replace("\\", "/")).as_posix()
    recorded_manifests = sorted({str(p.get("dataset_manifest_sha256")) for p in policies.values()})
    recorded_times = sorted({str(p.get("calibrated_at")) for p in policies.values()})
    encoder = next((model.get("model_id") for model in manifest["models"]), None)
    rows = [
        _row("answer set SHA-256", answer_set.get("sha256"), files.get(answers_name)),
        _row(
            "manifest SHA-256 in the policy metadata of every variant",
            recorded_manifests,
            [files.get(label(root, paths.manifest))],
        ),
        _row("calibration time", recorded_times, [str(calibration.get("calibrated_at"))]),
        _row("encoder", report.get("encoder"), encoder),
        _row("slice", report.get("slice_id"), spec.slice_id),
    ]
    written = _parse_time(str(report.get("generated_at", "")))
    later = [
        name
        for group in manifest[ARTIFACTS]["groups"].values()
        for name in group["files"]
        if written is not None and _modified(root / name) > written
    ]
    recorded_source = ((report.get("provenance") or {}).get("source_snapshot") or {}).get("sha256")
    current_source = take_snapshot(root).sha256
    return {
        "path": report_path.as_posix(),
        "sha256": file_sha256(report_path),
        "generated_at": report.get("generated_at"),
        "identifiers_recorded_in_the_evaluation": rows,
        "build_artifacts_modified_after_the_evaluation": later,
        "consistent": all(row["match"] for row in rows) and not later and written is not None,
        "source_snapshot_recorded_in_the_evaluation": recorded_source,
        "source_snapshot_now": current_source,
        "source_now_is_the_evaluated_source": recorded_source == current_source,
        "statement": (
            "These inputs were fingerprinted after the evaluation was written, not while it ran. Every "
            "identifier the evaluation recorded of its inputs is compared above, and build artifacts "
            "modified after it are listed. Agreement shows that the current inputs are consistent with "
            "the evaluation; a reproduction run is the stronger check."
        ),
    }


def differences_between_reports(first: Mapping[str, Any], second: Mapping[str, Any]) -> list[str]:
    """JSON paths at which two evaluation reports differ, ignoring the fields that change with every run
    (time, timing sample, provenance). Empty when the second reproduces the first."""
    return _differences(
        {key: value for key, value in first.items() if key not in VOLATILE_REPORT_FIELDS},
        {key: value for key, value in second.items() if key not in VOLATILE_REPORT_FIELDS},
        "",
    )


def cmd_evaluation_inputs(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    manifest = collect_evaluation_inputs(settings, spec, args.cases)
    if args.check is not None:
        recorded = _read_json(args.check)
        if recorded is None:
            print(f"error: no readable manifest at {args.check}", file=sys.stderr)
            return EXIT_USAGE
        return _report_differences(
            compare_inputs(recorded, manifest, Path()), args.check, f"inputs {manifest['sha256']}"
        )
    print(f"evaluation inputs: {manifest['sha256']} ({manifest['files']} files; not the source snapshot)")
    for layer in (REPOSITORY, ARTIFACTS):
        print(f"  {layer}: {manifest[layer]['sha256']} ({manifest[layer]['files']} files)")
    for model in manifest["models"]:
        checksum = (model.get("weights") or {}).get("sha256")
        print(f"  model {model['component']}: {model['model_id']} (weights {checksum}; not hashed here)")
    print(f"  complete: {manifest['complete']}; checks passed: {manifest['checks_ok']}")
    for name in manifest["missing"]:
        print(f"  missing: {name}")
    if args.evaluation is not None:
        if _read_json(args.evaluation) is None:
            print(f"error: no readable evaluation report at {args.evaluation}", file=sys.stderr)
            return EXIT_USAGE
        manifest["evaluation"] = relation_to_evaluation(manifest, args.evaluation, settings, spec)
        print(f"  consistent with {args.evaluation}: {manifest['evaluation']['consistent']}")
    if args.out is not None:
        _write_json(args.out, {"recorded_at": _now(), **manifest})
        print(f"manifest: {args.out}")
    return EXIT_OK


# --- helpers ------------------------------------------------------------------------------------------------


def _report_differences(differences: list[str], manifest: Path, what: str) -> int:
    """DIFFERENT for any real difference. Files whose bytes differ only by CRLF against LF are listed under
    a SAME result: the same text, as a clean checkout (LF) and a Windows working tree (CRLF) hold it."""
    endings = [line for line in differences if line.startswith(LINE_ENDINGS_ONLY)]
    real = [line for line in differences if not line.startswith(LINE_ENDINGS_ONLY)]
    if real:
        print(f"DIFFERENT: {len(real)} difference(s) from {manifest}")
        for line in [*real, *endings][:MAX_DIFFERENCES_SHOWN]:
            print(f"  {line}")
        return EXIT_DIFFERENT
    if endings:
        print(
            f"SAME CONTENT: {what} differs from what {manifest} records only by the line endings of "
            f"{len(endings)} file(s) (CRLF against LF)"
        )
        for line in endings[:MAX_DIFFERENCES_SHOWN]:
            print(f"  {line}")
        return EXIT_OK
    print(f"SAME: {what} is what {manifest} records")
    return EXIT_OK


def _row(what: str, recorded: Any, current: Any) -> dict[str, Any]:
    return {"what": what, "recorded": recorded, "current": current, "match": recorded == current}


def _differences(first: Any, second: Any, path: str) -> list[str]:
    if isinstance(first, Mapping) and isinstance(second, Mapping):
        found: list[str] = []
        for key in sorted(set(first) | set(second)):
            found.extend(_differences(first.get(key), second.get(key), f"{path}/{key}"))
        return found
    return [] if first == second else [path]


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return loaded if isinstance(loaded, dict) else None


def _write_json(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _parse_time(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def _modified(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
