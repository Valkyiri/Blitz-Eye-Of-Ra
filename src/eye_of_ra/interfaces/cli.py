"""``eye-of-ra`` command line: data validation plus the vertical-slice workflow (``cli_slice``).

Exit codes: 0 valid, 1 validation errors or failed run, 2 usage or input error (unreadable files, bad schema).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import SettingsError

from eye_of_ra import __version__
from eye_of_ra.adapters.manifest_io import read_manifest_lines
from eye_of_ra.adapters.registry_loader import RegistryLoadError, load_registry
from eye_of_ra.adapters.schema_checker import JsonSchemaChecker, SchemaLoadError
from eye_of_ra.adapters.slice_loader import SliceSpecError
from eye_of_ra.application.validate_manifest import ManifestReport, validate_manifest
from eye_of_ra.application.validate_registry import RegistryReport, validate_registry
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.errors import DomainError, ValidationIssue
from eye_of_ra.interfaces import (
    cli_answer_audit,
    cli_answers,
    cli_api,
    cli_deploy,
    cli_fusion,
    cli_gate3,
    cli_multilingual,
    cli_portal,
    cli_provenance,
    cli_release,
    cli_research,
    cli_slice,
    cli_text,
)
from eye_of_ra.interfaces.composition import UnsupportedConfigurationError, check_settings

EXIT_OK = 0
EXIT_VALIDATION_FAILED = 1
EXIT_USAGE = 2


def build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eye-of-ra", description="Blitz: Eye of Ra tools")
    parser.add_argument("--version", action="version", version=f"eye-of-ra {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    registry = commands.add_parser("validate-registry", help="check data/landmarks.json invariants")
    registry.add_argument("--registry", type=Path, default=settings.registry_path, help="registry JSON path")
    registry.add_argument("--json", action="store_true", help="print the report as JSON")
    registry.set_defaults(handler=_run_validate_registry)

    manifest = commands.add_parser(
        "validate-manifest", help="validate a JSON Lines manifest (schema + registry rules)"
    )
    manifest.add_argument("manifest", type=Path, help="manifest .jsonl path")
    manifest.add_argument("--registry", type=Path, default=settings.registry_path, help="registry JSON path")
    manifest.add_argument("--schema", type=Path, default=settings.manifest_schema_path, help="schema path")
    manifest.add_argument("--report", type=Path, default=None, help="write the JSON report to this path")
    manifest.add_argument("--json", action="store_true", help="print the report as JSON")
    manifest.set_defaults(handler=_run_validate_manifest)

    cli_slice.register(commands, settings)
    cli_research.register(commands, settings)
    cli_text.register(commands, settings)
    cli_fusion.register(commands, settings)
    cli_answers.register(commands, settings)
    cli_multilingual.register(commands, settings)
    cli_answer_audit.register(commands, settings)
    cli_provenance.register(commands, settings)
    cli_release.register(commands, settings)
    cli_gate3.register(commands, settings)
    cli_api.register(commands, settings)
    cli_portal.register(commands, settings)
    cli_deploy.register(commands, settings)
    return parser


def tolerate_console_encoding() -> None:
    """Manifest text is UTF-8 but a Windows console may be cp1252: escape unencodable characters in output
    instead of crashing mid-report (the encoding itself is left to the console)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    tolerate_console_encoding()
    try:
        settings = Settings()
    except ValidationError as exc:
        # The names of the settings and what is wrong with them; not the values, which may be secrets.
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'settings'}: "
            f"{str(error['msg']).removeprefix('Value error, ')}"
            for error in exc.errors(include_input=False, include_url=False)
        )
        print(f"error: invalid configuration: {problems}", file=sys.stderr)
        return EXIT_USAGE
    except SettingsError as exc:
        # A list or mapping setting that is not JSON. The message names the setting, not its value.
        print(f"error: invalid configuration: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except (UnicodeDecodeError, OSError) as exc:
        # The .env file is not UTF-8 text or cannot be read: its content and its path are not shown.
        print(
            f"error: invalid configuration: the .env file cannot be read ({type(exc).__name__})",
            file=sys.stderr,
        )
        return EXIT_USAGE
    try:
        check_settings(settings)
    except UnsupportedConfigurationError as exc:
        print(f"error: invalid configuration: {exc}", file=sys.stderr)
        return EXIT_USAGE
    args = build_parser(settings).parse_args(argv)
    try:
        return int(args.handler(args, settings))
    except (RegistryLoadError, SchemaLoadError, SliceSpecError, DomainError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE


def _run_validate_registry(args: argparse.Namespace, _settings: Settings) -> int:
    report = validate_registry(load_registry(args.registry))
    _emit_registry(report, as_json=args.json)
    return EXIT_OK if report.ok else EXIT_VALIDATION_FAILED


def _run_validate_manifest(args: argparse.Namespace, _settings: Settings) -> int:
    registry = load_registry(args.registry)
    registry_report = validate_registry(registry)
    if not registry_report.ok:
        print(f"registry {args.registry} is invalid; refusing to validate the manifest", file=sys.stderr)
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
