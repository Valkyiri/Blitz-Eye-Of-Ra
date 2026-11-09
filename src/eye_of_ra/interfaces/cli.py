"""``eye-of-ra`` command line: validate the landmark registry and dataset manifests.

Exit codes: 0 valid, 1 validation errors found, 2 usage or input error (unreadable files, invalid schema).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from eye_of_ra import __version__
from eye_of_ra.adapters.manifest_io import read_manifest_lines
from eye_of_ra.adapters.registry_loader import RegistryLoadError, load_registry
from eye_of_ra.adapters.schema_checker import JsonSchemaChecker, SchemaLoadError
from eye_of_ra.application.validate_manifest import ManifestReport, validate_manifest
from eye_of_ra.application.validate_registry import RegistryReport, validate_registry
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.errors import ValidationIssue

EXIT_OK = 0
EXIT_VALIDATION_FAILED = 1
EXIT_USAGE = 2


def build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eye-of-ra", description="Blitz: Eye of Ra data validation tools")
    parser.add_argument("--version", action="version", version=f"eye-of-ra {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    registry = commands.add_parser("validate-registry", help="check data/landmarks.json invariants")
    registry.add_argument("--registry", type=Path, default=settings.registry_path, help="registry JSON path")
    registry.add_argument("--json", action="store_true", help="print the report as JSON")

    manifest = commands.add_parser(
        "validate-manifest", help="validate a JSON Lines manifest (schema + registry rules)"
    )
    manifest.add_argument("manifest", type=Path, help="manifest .jsonl path")
    manifest.add_argument("--registry", type=Path, default=settings.registry_path, help="registry JSON path")
    manifest.add_argument(
        "--schema", type=Path, default=settings.manifest_schema_path, help="manifest schema path"
    )
    manifest.add_argument("--report", type=Path, default=None, help="write the JSON report to this path")
    manifest.add_argument("--json", action="store_true", help="print the report as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    settings = Settings()
    args = build_parser(settings).parse_args(argv)
    try:
        if args.command == "validate-registry":
            return _run_validate_registry(args)
        return _run_validate_manifest(args)
    except (RegistryLoadError, SchemaLoadError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE


def _run_validate_registry(args: argparse.Namespace) -> int:
    report = validate_registry(load_registry(args.registry))
    _emit_registry(report, as_json=args.json)
    return EXIT_OK if report.ok else EXIT_VALIDATION_FAILED


def _run_validate_manifest(args: argparse.Namespace) -> int:
    registry = load_registry(args.registry)
    registry_report = validate_registry(registry)
    if not registry_report.ok:
        print(
            f"registry {args.registry} is invalid; refusing to validate the manifest against it",
            file=sys.stderr,
        )
        _emit_registry(registry_report, as_json=args.json)
        return EXIT_VALIDATION_FAILED
    report = validate_manifest(read_manifest_lines(args.manifest), registry, JsonSchemaChecker(args.schema))
    if args.report is not None:
        args.report.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    _emit_manifest(report, as_json=args.json)
    return EXIT_OK if report.ok else EXIT_VALIDATION_FAILED


def _emit_registry(report: RegistryReport, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report.to_dict(), indent=2))
        return
    print(
        f"registry {report.registry_version} ({report.status}): {report.regions} regions, "
        f"{report.sites} sites, {report.landmarks} landmarks ({report.recognition_targets} targets, "
        f"{report.reserve} reserve), {report.confusable_groups} confusable groups"
    )
    _emit_issues(report.issues, report.ok)


def _emit_manifest(report: ManifestReport, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report.to_dict(), indent=2))
        return
    print(
        f"manifest: {report.lines_total} lines, {report.schema_valid} schema-valid, "
        f"{report.records_checked} records checked (stages {report.stage_counts}, "
        f"splits {report.split_counts}); license table {report.license_table_version}"
    )
    _emit_issues(report.issues, report.ok)


def _emit_issues(issues: Sequence[ValidationIssue], ok: bool) -> None:
    for issue in issues:
        print(issue.render())
    print("RESULT: OK" if ok else "RESULT: FAILED")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
