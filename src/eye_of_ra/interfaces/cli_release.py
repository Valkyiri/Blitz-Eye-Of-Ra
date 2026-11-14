"""Release and handover commands (Milestone 12).

- ``release-manifest``: writes (``--out``) or checks (``--check``) the release and handover manifest
  (``adapters/release_manifest.py``): the commit and source fingerprint, Python and the locked dependencies,
  the encoder and its pinned revision, the dataset manifests and their checksums, the preregistered production
  configuration and thresholds, the corpus, the contract, the CI commands, the generated reports, the assets a
  new machine must be given, and the research statuses, each with how it is known.
- ``model-provenance``: what the local Hugging Face cache shows about the encoder weights of the pinned commit
  (``adapters/model_provenance.py``). Offline by default; ``--online`` makes ONE metadata request to the Hub
  (no weights are downloaded) and is the procedure that would close D-Q36. Run it only with the owner's
  authorisation for network access.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from eye_of_ra.adapters.model_provenance import (
    NOT_VERIFIED,
    Fetcher,
    UpstreamEvidence,
    assess,
    fetch_upstream,
    inspect_cache,
)
from eye_of_ra.adapters.release_manifest import (
    EVIDENCE_CLASSES,
    FORMAT_VERSION,
    HASH_METHOD,
    KEY_PACKAGES,
    KIND,
    compare_manifests,
    file_record,
    gate3_acceptance,
    lock_packages,
    manifest_summary,
    preregistered_production,
    recorded_weights,
    workflow_commands,
)
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.adapters.source_snapshot import run_provenance, take_snapshot
from eye_of_ra.config.settings import Settings
from eye_of_ra.interfaces.api import API_CONTRACT_VERSION
from eye_of_ra.interfaces.composition import slice_paths

EXIT_OK = 0
EXIT_DIFFERENT = 1
EXIT_USAGE = 2
WEIGHTS_FILE: Final = "model.safetensors"
EVALUATION_INPUTS: Final = Path("reports/milestone_09_evaluation_inputs.json")
PREREGISTRATION: Final = Path("reports/milestone_09_preregistration.json")
GATE3_RESULT: Final = Path("reports/milestone_09_gate3_eval.json")
CONTRACT: Final = Path("contracts/openapi-v1.json")
WORKFLOW: Final = Path(".github/workflows/ci.yml")
REMOTE: Final = "https://github.com/Valkyiri/Blitz-Eye-Of-Ra"
PERMITTED_SPLITS: Final = ("gallery", "calib", "val")
"""Splits whose images development may read; the frozen test split and the holdout are never opened here."""
DECLARED_STATUS: Final = (
    ("Gate 3", "NOT PASSED", "D-034"),
    ("Gate B", "OPEN", "D-026, D-Q19"),
    ("Gate 2 independent evaluation", "OPEN", "D-Q23"),
    ("AC-10, AC-11, AC-12, AC-14", "DELEGATED / PENDING", "D-032, D-Q25"),
    ("Human audits (labels, questions, answers)", "PENDING", "D-032"),
    ("AC-15", "PENDING reference hardware (D-Q35)", "D-038"),
    ("AC-16", "NOT MET: the Milestone 9 report was not reproduced from a clean clone (D-Q31)", "D-039"),
    ("AC-18", "NOT MET", "D-038, D-Q34"),
    ("NFR-3", "NOT MET", "reports/milestone_11_security_reliability.md"),
    ("Container", "BLOCKED / NOT VERIFIED", "D-038, D-Q7"),
    ("Upstream model provenance", "NOT VERIFIED", "D-Q36"),
    ("Gate 4", "NOT PASSED", "PROJECT_SPEC.md §8"),
)
"""Statuses the documents state (IMPLEMENTATION_STATUS.md, DECISIONS.md); copied, never computed here."""
GENERATED: Final = (
    (
        "reports/milestone_09_research_validation.md",
        "eye-of-ra gate3-report --update",
        "eye-of-ra gate3-report --check",
    ),
    (
        "reports/milestone_09_reproducibility.json",
        "eye-of-ra gate3-report --manifest FILE",
        "eye-of-ra gate3-report --check-manifest reports/milestone_09_reproducibility.json",
    ),
    ("contracts/openapi-v1.json", "eye-of-ra openapi", "eye-of-ra openapi --check"),
    (
        "reports/milestone_09_evaluation_inputs.json",
        "eye-of-ra evaluation-inputs --out FILE",
        "eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json",
    ),
    (
        "reports/milestone_11_source_snapshot.json",
        "eye-of-ra source-snapshot --out FILE",
        "eye-of-ra source-snapshot --check reports/milestone_11_source_snapshot.json",
    ),
    (
        "reports/milestone_12_source_snapshot.json",
        "eye-of-ra source-snapshot --out FILE",
        "eye-of-ra source-snapshot --check reports/milestone_12_source_snapshot.json",
    ),
    (
        "reports/milestone_08_answer_audit/",
        "eye-of-ra answer-audit-package",
        "eye-of-ra answer-audit-package --check",
    ),
)
IMMUTABLE: Final = (
    "reports/milestone_09_gate3_eval.json",
    "reports/milestone_09_preregistration.json",
    "reports/milestone_09_test_access_ledger.json",
)


CHECK_INPUTS: Final = "eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json"
ASSETS: Final = (
    {
        "name": "slice images",
        "location": "data/store/<characters 5 and 6 of the id>/<image id>.jpg (git-ignored)",
        "obtained_by": "a copy from a machine that has them. No command rebuilds the store of a frozen "
        "dataset version: collect-slice refuses an existing manifest, and its --append adds new records",
        "verified_by": "eye-of-ra release-manifest (machine.images: each present file's SHA-256 against its "
        "manifest record)",
        "development_reads": ", ".join(PERMITTED_SPLITS),
    },
    {
        "name": "encoder weights",
        "location": "the Hugging Face cache: models--timm--<model>/snapshots/<revision>/model.safetensors",
        "obtained_by": "a copy of the cache folder; or, with authorised network access, one eye-of-ra ask on "
        "a development photograph, which downloads the pinned commit and refuses bytes other than the "
        "recorded ones. Never build-gallery: it would record whatever weights it loaded",
        "verified_by": "eye-of-ra model-provenance (local bytes) and the start-up check of serve and ask",
    },
    {
        "name": "gallery index and calibration",
        "location": "artifacts/<slice>/gallery/ and artifacts/<slice>/calibration.json (git-ignored)",
        "obtained_by": "a copy; or eye-of-ra build-gallery and eye-of-ra calibrate (they read the gallery "
        "and calibration images only), with weights model-provenance reports MATCH and all images present",
        "verified_by": f"a copy: {CHECK_INPUTS}; a rebuild: gallery_build.json names the recorded weights "
        "checksum and missing_files is empty, and release-manifest reports "
        "machine.artifacts.calibration_matches_preregistration (a rebuilt calibration records a new time, so "
        "its bytes differ)",
    },
    {
        "name": "embedding cache",
        "location": "artifacts/<slice>/embeddings/ (git-ignored)",
        "obtained_by": "a copy only: rebuilding it (eye-of-ra embed-splits) encodes every split, the frozen "
        "test split and the holdout included, which the test-access protocol does not permit",
        "verified_by": CHECK_INPUTS,
    },
)
"""Assets a new machine must be given (not in git, D-008), how to obtain each and how to verify it."""


def register(commands: Any, settings: Settings) -> None:
    manifest = commands.add_parser(
        "release-manifest", help="write or check the release and handover manifest (Milestone 12)"
    )
    manifest.add_argument("--out", type=Path, default=None, help="write the manifest here")
    manifest.add_argument("--check", type=Path, default=None, help="compare with a recorded manifest")
    manifest.set_defaults(handler=cmd_release_manifest)
    provenance = commands.add_parser(
        "model-provenance",
        help="what the local model cache shows about the pinned encoder weights; --online asks the Hub",
    )
    provenance.add_argument(
        "--online",
        action="store_true",
        help="ONE metadata request to the Hugging Face Hub, no download; needs authorised network access",
    )
    provenance.set_defaults(handler=cmd_model_provenance)


def cmd_release_manifest(args: argparse.Namespace, settings: Settings) -> int:
    current = build_release_manifest(settings, Path())
    if args.check is not None:
        try:
            recorded = json.loads(args.check.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"error: no readable manifest at {args.check}", file=sys.stderr)
            return EXIT_USAGE
        failures, machine = compare_manifests(recorded, current)
        for path in machine:
            print(f"machine-local difference (not a failure): {path}")
        if failures:
            for path in failures[:20]:
                print(f"DIFFERENT: {path}")
            print(f"RESULT: DIFFERENT ({len(failures)} repository values)")
            return EXIT_DIFFERENT
        print(f"RESULT: SAME (repository values of {args.check})")
        return EXIT_OK
    summary = current["machine"]["model"]
    repository, model = current["repository"], current["model"]
    print(f"commit {repository['base_commit']}, source {repository['source_snapshot_sha256']}")
    print(
        f"model {model['repo_id']}@{model['revision']}: local {summary['local_sha256_status']}, "
        f"upstream {model['upstream_status']}"
    )
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(current, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
        )
        print(f"manifest: {args.out}")
    return EXIT_OK


def cmd_model_provenance(
    args: argparse.Namespace,
    settings: Settings,
    fetcher: Fetcher = fetch_upstream,
    cache_root: Path | None = None,
) -> int:
    repo_id = f"timm/{settings.encoder_model}"
    model_id = f"timm:{settings.encoder_model}@{settings.encoder_image_size}"
    if not EVALUATION_INPUTS.is_file():
        print(
            f"error: {EVALUATION_INPUTS.as_posix()} not found; run from the repository root", file=sys.stderr
        )
        return EXIT_USAGE
    recorded = recorded_weights(EVALUATION_INPUTS, model_id)
    recorded_sha = recorded.get("sha256") if recorded else None
    cache = inspect_cache(cache_root or _hub_cache(), repo_id, settings.encoder_revision, WEIGHTS_FILE)
    upstream: UpstreamEvidence | None = None
    if args.online:
        if os.environ.get("HF_HUB_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}:
            print("error: --online asks the Hub, but HF_HUB_OFFLINE is set", file=sys.stderr)
            return EXIT_USAGE
        try:
            upstream = fetcher(repo_id, settings.encoder_revision, WEIGHTS_FILE)
        except Exception as exc:
            print(
                f"error: the Hub did not answer the metadata request ({type(exc).__name__})", file=sys.stderr
            )
            return EXIT_DIFFERENT
    findings, verified = assess(cache, recorded_sha, upstream)
    print(f"model {repo_id}, file {WEIGHTS_FILE}, pinned commit {settings.encoder_revision}")
    print(f"recorded checksum ({EVALUATION_INPUTS.as_posix()}): {recorded_sha or 'none'}")
    for finding in findings:
        print(f"  [{finding.status}] {finding.check}: {finding.detail}")
    local_ok = cache.sha256 is not None and cache.sha256 == recorded_sha
    if cache.sha256 is None:
        local = "MISSING: the weights of the pinned commit are not in the local cache"
    else:
        local = f"{'MATCH' if local_ok else 'DO NOT MATCH'} the recorded checksum"
    print(
        f"RESULT: local bytes {local}; upstream "
        f"{'VERIFIED' if verified else ('MISMATCH' if upstream is not None else NOT_VERIFIED + ' (D-Q36)')}"
    )
    if not local_ok or (upstream is not None and not verified):
        return EXIT_DIFFERENT
    return EXIT_OK


def build_release_manifest(settings: Settings, root: Path) -> dict[str, Any]:
    """``settings`` describe this machine (the ``machine`` section). Repository values come from the code's
    own defaults, so that an environment variable or a ``.env`` file cannot change them."""
    defaults = Settings.model_construct()
    snapshot = take_snapshot(root)
    provenance = run_provenance(root)
    production = preregistered_production(root / PREREGISTRATION)
    model_id = f"timm:{defaults.encoder_model}@{defaults.encoder_image_size}"
    weights = recorded_weights(root / EVALUATION_INPUTS, model_id)
    contract = json.loads((root / CONTRACT).read_text(encoding="utf-8"))
    return {
        "format_version": FORMAT_VERSION,
        "kind": KIND,
        "evidence_classes": EVIDENCE_CLASSES,
        "file_hashes": HASH_METHOD,
        "recorded_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": {
            "evidence": "repository",
            "remote": REMOTE,
            "base_commit": provenance["base_commit"],
            "source_matches_base_commit": provenance["source_matches_base_commit"],
            "source_snapshot_sha256": snapshot.sha256,
            "source_files": len(snapshot.files),
            "note": "The source snapshot identifies the code; the base commit identifies the code only when "
            "source_matches_base_commit is true.",
        },
        "python": {
            "evidence": "repository",
            "version_file": (root / ".python-version").read_text(encoding="utf-8").strip(),
            "pyproject": file_record(root, "pyproject.toml"),
        },
        "dependencies": {
            "evidence": "repository",
            "lock_file": file_record(root, "uv.lock"),
            **lock_packages(root / "uv.lock", KEY_PACKAGES),
            "install": "uv sync --locked (uv sync --locked --offline reuses the local package cache)",
            "linux_note": "On Linux the lock file installs PyTorch from PyPI with its CUDA packages; a "
            "CPU-only image needs another package index, an owner decision (D-038, D-Q7).",
        },
        "model": {
            "evidence": "repository",
            "encoder": model_id,
            "repo_id": f"timm/{defaults.encoder_model}",
            "file": WEIGHTS_FILE,
            "revision": defaults.encoder_revision,
            "recorded_weights": weights,
            "recorded_in": EVALUATION_INPUTS.as_posix(),
            "upstream_status": NOT_VERIFIED,
            "upstream_evidence": "unverified",
            "upstream_procedure": "eye-of-ra model-provenance --online (one metadata request, no download; "
            "needs authorised network access, D-Q36)",
        },
        "datasets": [
            _dataset(defaults, root, spec_file)
            for spec_file in sorted((root / "data/slice").glob("slice-*.json"))
        ],
        "reference_data": {
            "evidence": "repository",
            "files": [
                file_record(root, "data/landmarks.json"),
                file_record(root, "data/manifest.schema.json"),
                file_record(root, "data/DATASET_PROTOCOL.md"),
            ],
        },
        "production_configuration": {
            "evidence": "repository",
            "source": PREREGISTRATION.as_posix(),
            "note": "Frozen by the Gate 3 preregistration; the service's defaults are compared with it.",
            **production,
            "settings_defaults_match": _settings_match(defaults, production),
        },
        "corpus": {
            "evidence": "repository",
            "sources": file_record(root, "data/corpus/sources.json"),
            "files": [
                file_record(root, f"data/corpus/{settings_slice}/{name}")
                for settings_slice in _corpus_slices(root)
                for name in ("corpus.json", "chunks.jsonl", "aliases.json")
            ],
            "evaluation_sets": [
                file_record(root, "data/corpus/eval/questions-0.1.0.json"),
                file_record(root, "data/corpus/eval/answers-0.1.0.json"),
            ],
        },
        "api": {
            "evidence": "repository",
            "contract_version": API_CONTRACT_VERSION,
            "document": file_record(root, CONTRACT.as_posix()),
            "document_version": contract.get("info", {}).get("version"),
            "paths": sorted(contract.get("paths", {})),
        },
        "ci": {
            "evidence": "repository",
            "workflow": file_record(root, WORKFLOW.as_posix()),
            "commands": workflow_commands(root / WORKFLOW),
        },
        "reports": {
            "evidence": "repository",
            "immutable": [file_record(root, name) for name in IMMUTABLE],
            "generated": [
                {**file_record(root, name), "generated_by": made, "checked_by": checked}
                for name, made, checked in GENERATED
                if not name.endswith("/")
            ]
            + [
                {"path": name, "generated_by": made, "checked_by": checked}
                for name, made, checked in GENERATED
                if name.endswith("/")
            ],
        },
        "assets": {
            "evidence": "declared",
            "note": "Not in git (D-008). An operator gives a new machine these; the commands verify them.",
            "items": [dict(item) for item in ASSETS],
        },
        "research_status": {
            "gate3_acceptance": {
                "evidence": "repository",
                "source": GATE3_RESULT.as_posix(),
                "statuses": gate3_acceptance(root / GATE3_RESULT),
            },
            "declared": {
                "evidence": "declared",
                "statuses": [
                    {"item": item, "status": status, "source": source}
                    for item, status, source in DECLARED_STATUS
                ],
            },
        },
        "machine": _machine(settings, root, weights),
    }


def _dataset(settings: Settings, root: Path, spec_file: Path) -> dict[str, Any]:
    spec = load_slice_spec(spec_file)
    relative = spec_file.relative_to(root) if spec_file.is_absolute() else spec_file
    manifest_dir = Path("data/manifests") / spec.slice_id
    return {
        "evidence": "repository",
        "slice_id": spec.slice_id,
        "dataset_version": spec.dataset_version,
        "seed": spec.seed,
        "specification": file_record(root, relative.as_posix()),
        **manifest_summary(
            root, (manifest_dir / "manifest.jsonl").as_posix(), (manifest_dir / "MANIFEST_SHA256").as_posix()
        ),
        "current": spec_file.resolve() == (root / settings.slice_spec_path).resolve(),
    }


def _corpus_slices(root: Path) -> list[str]:
    return sorted(path.name for path in (root / "data/corpus").glob("slice-*") if path.is_dir())


def _settings_match(settings: Settings, production: dict[str, Any]) -> dict[str, bool]:
    pipeline = production.get("pipeline", {})
    names = (
        "text_retriever",
        "fusion_policy",
        "answer_policy",
        "text_evidence_k",
        "max_answer_claims",
        "visitor_info_max_age_days",
        "answer_intent_evidence",
        "visual_max_per_group",
    )
    matches = {name: getattr(settings, name) == pipeline.get(name) for name in names if name in pipeline}
    matches["encoder"] = f"timm:{settings.encoder_model}@{settings.encoder_image_size}" == pipeline.get(
        "encoder"
    )
    return matches


def _machine(settings: Settings, root: Path, weights: dict[str, Any] | None) -> dict[str, Any]:
    """This machine's assets. Images of the frozen test split and of the holdout are not looked at."""
    spec = load_slice_spec(root / settings.slice_spec_path)
    paths = slice_paths(settings, spec)
    cache = inspect_cache(
        _hub_cache(), f"timm/{settings.encoder_model}", settings.encoder_revision, WEIGHTS_FILE
    )
    recorded_sha = weights.get("sha256") if weights else None
    findings, _verified = assess(cache, recorded_sha, None)
    production = preregistered_production(root / PREREGISTRATION)["recognition"]
    calibration = _read(paths.calibration)
    defaults = Settings.model_construct()
    return {
        "evidence": "machine",
        "python": platform.python_version(),
        "platform": platform.platform(terse=True),
        "settings_differing_from_defaults": sorted(
            name for name in Settings.model_fields if getattr(settings, name) != getattr(defaults, name)
        ),
        "model": {
            "local_file_present": cache.snapshot_file is not None,
            "local_sha256_status": next(f.status for f in findings if f.check.startswith("local SHA-256")),
            "findings": [{"check": f.check, "status": f.status} for f in findings],
        },
        "artifacts": {
            "gallery_build_present": (paths.gallery_dir / "gallery_build.json").is_file(),
            "calibration_present": calibration is not None,
            "calibration_matches_preregistration": None
            if calibration is None
            else all(
                calibration.get(key) == production.get(key)
                for key in ("recognizer", "rule", "threshold", "min_margin")
            ),
            "embedding_cache_present": any((paths.artifacts_dir / "embeddings").glob("*.npy")),
        },
        "images": _images(paths.manifest, Path(settings.image_store_dir)),
    }


def _images(manifest: Path, store: Path) -> dict[str, Any]:
    """The images of the permitted splits: present, and verified (their bytes have the SHA-256 of their
    manifest record). Nothing is decoded; images of the test split and the holdout are not looked at."""
    if not manifest.is_file():
        return {"manifest": "missing"}
    wanted: dict[str, int] = dict.fromkeys(PERMITTED_SPLITS, 0)
    present: dict[str, int] = dict.fromkeys(PERMITTED_SPLITS, 0)
    verified: dict[str, int] = dict.fromkeys(PERMITTED_SPLITS, 0)
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        split, image_id = record.get("split"), record.get("image_id")
        if split not in wanted or not image_id:
            continue
        wanted[split] += 1
        path = store / image_id[4:6] / f"{image_id}.jpg"
        if path.is_file():
            present[split] += 1
            verified[split] += int(hashlib.sha256(path.read_bytes()).hexdigest() == record.get("sha256"))
    return {
        "splits_checked": list(PERMITTED_SPLITS),
        "expected": wanted,
        "present": present,
        "verified": verified,
    }


def _read(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _hub_cache() -> Path:
    from huggingface_hub import constants  # noqa: PLC0415 - the cache location only, no network

    return Path(constants.HF_HUB_CACHE)
