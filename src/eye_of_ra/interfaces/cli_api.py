"""API contract command: ``openapi`` writes or checks the committed OpenAPI document of the v1 API.

The document is never written by hand: it is what the application itself serves at ``/v1/openapi.json``,
serialised with sorted keys. ``--check`` fails when the committed copy and the application differ, which is
also what the contract test asserts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any, Final

from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.interfaces.api import UnsupportedConfigurationError, create_app
from eye_of_ra.interfaces.composition import PipelineUnavailableError

CONTRACT_PATH: Final = Path("contracts/openapi-v1.json")
EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_USAGE: Final = 2


def register(commands: Any, settings: Settings) -> None:
    openapi = commands.add_parser(
        "openapi", help="write the OpenAPI document of the v1 API, or check the committed copy against it"
    )
    openapi.add_argument("--out", type=Path, default=CONTRACT_PATH, help="the committed contract file")
    openapi.add_argument(
        "--check", action="store_true", help="compare the file with the application instead of writing it"
    )
    openapi.set_defaults(handler=cmd_openapi)


def openapi_document(settings: Settings) -> dict[str, Any]:
    """The OpenAPI document of the application as it is built for serving. The schema does not depend on
    the slice artifacts, so no pipeline is loaded."""

    def no_pipeline() -> SlicePipeline:
        raise PipelineUnavailableError("the contract is generated without a pipeline")

    return create_app(no_pipeline, settings).openapi()


def render_openapi(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def contract_differences(committed: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Where two OpenAPI documents differ, by path and by schema name (enough to see what changed)."""
    differences: list[str] = []
    for section in sorted(set(committed) | set(current)):
        if committed.get(section) == current.get(section):
            continue
        before, after = committed.get(section), current.get(section)
        named: list[str] = []
        if section == "paths" and isinstance(before, dict) and isinstance(after, dict):
            named = _named_differences("path", before, after)
        elif section == "components" and isinstance(before, dict) and isinstance(after, dict):
            named = _named_differences("schema", before.get("schemas") or {}, after.get("schemas") or {})
            rest_before = {key: value for key, value in before.items() if key != "schemas"}
            rest_after = {key: value for key, value in after.items() if key != "schemas"}
            if rest_before != rest_after:
                named.append("components outside schemas differ")
        # A difference that cannot be named is still a difference.
        differences.extend(named or [f"{section} differs"])
    return differences


def _named_differences(kind: str, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for name in sorted(set(before) | set(after)):
        if name not in after:
            found.append(f"{kind} {name}: in the file, not in the application")
        elif name not in before:
            found.append(f"{kind} {name}: in the application, not in the file")
        elif before[name] != after[name]:
            found.append(f"{kind} {name}: differs")
    return found


def cmd_openapi(args: argparse.Namespace, settings: Settings) -> int:
    try:
        current = openapi_document(settings)
    except UnsupportedConfigurationError as exc:
        print(f"cannot build the application with these settings: {exc}")
        return EXIT_USAGE
    text = render_openapi(current)
    path: Path = args.out
    if not args.check:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        print(f"wrote {path.as_posix()} ({len(current['paths'])} paths, sha256 {digest})")
        return EXIT_OK
    try:
        committed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {path.as_posix()}: {type(exc).__name__}")
        return EXIT_USAGE
    differences = contract_differences(committed, current)
    if differences:
        print(f"STALE: {path.as_posix()} does not match the application")
        for difference in differences:
            print(f"  {difference}")
        print("regenerate it with: eye-of-ra openapi")
        return EXIT_FAILED
    print(f"CURRENT: {path.as_posix()} matches the application ({len(current['paths'])} paths)")
    return EXIT_OK
