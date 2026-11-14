"""The release and handover manifest (Milestone 12, AC-16, NFR-8): one machine-readable record of what a new
engineer needs to rebuild the development environment, and of how each statement in it is known.

Every section is built from files that already hold the truth: the lock file, the slice specifications and
manifests with their checksum sidecars, the committed Gate 3 preregistration (production configuration and
thresholds) and result (acceptance table), the evaluation-input record (model checksum), the contract and the
CI workflow. Nothing here is a second, editable copy of a research value. The evidence classes are:

- ``repository``: recomputed from files in the repository; anyone with the same commit gets the same values.
  ``eye-of-ra release-manifest --check`` compares these and fails on any difference;
- ``machine``: read from this machine's git-ignored assets (images, build artifacts, model cache); another
  machine may differ, and ``--check`` reports differences without failing;
- ``declared``: statuses stated by the named documents, copied, not computed;
- ``unverified``: claims that nobody has verified (for example the upstream origin of the weights).
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

FORMAT_VERSION: Final = 1
KIND: Final = (
    "Release and handover manifest (Milestone 12): what to rebuild, from which inputs, and how each value "
    "is known."
)
EVIDENCE_CLASSES: Final = {
    "repository": "recomputed from repository files by this command; the same commit gives the same values",
    "machine": "read from this machine's git-ignored assets; another machine may differ",
    "declared": "stated by the named document; copied here, not computed",
    "unverified": "a claim nobody has verified",
}
KEY_PACKAGES: Final = (
    "torch",
    "torchvision",
    "timm",
    "huggingface-hub",
    "safetensors",
    "numpy",
    "pillow",
    "fastapi",
    "starlette",
    "uvicorn",
    "h11",
    "pydantic",
    "pydantic-settings",
    "python-multipart",
)
VOLATILE: Final = frozenset({"recorded_at", "machine"})
"""Top-level fields that legitimately differ between two runs on the same commit."""
VOLATILE_REPOSITORY: Final = frozenset({"base_commit", "source_matches_base_commit"})
"""Fields of ``repository`` that change when the same files are committed."""


HASH_METHOD: Final = (
    "SHA-256 and size of each file's text as the repository stores it: CRLF line endings are counted as LF "
    "(.gitattributes stores text with LF; a Windows working tree may hold CRLF), so every checkout of one "
    "commit gives the same values."
)


def file_record(root: Path, relative: str) -> dict[str, Any]:
    """Path, SHA-256 and size of a repository file as git stores it (``HASH_METHOD``); ``missing`` when it is
    absent. Every file recorded here is text."""
    path = root / relative
    if not path.is_file():
        return {"path": relative, "missing": True}
    data = path.read_bytes().replace(bytes((13, 10)), bytes((10,)))
    return {"path": relative, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def lock_packages(lock_file: Path, names: Iterable[str]) -> dict[str, Any]:
    """Versions of the named packages as the lock file pins them, and how many CUDA packages it lists for
    Linux (the reason a CPU-only Linux image needs another package index, D-038)."""
    lock = tomllib.loads(lock_file.read_text(encoding="utf-8"))
    packages = {entry["name"]: entry for entry in lock.get("package", [])}
    wanted = {name: str(packages[name]["version"]) for name in names if name in packages}
    cuda = sorted(
        name for name in packages if name.startswith("nvidia-") or name in {"triton", "cuda-bindings"}
    )
    return {
        "requires_python": lock.get("requires-python"),
        "packages_total": len(packages),
        "versions": wanted,
        "linux_gpu_packages": len(cuda),
    }


def workflow_commands(workflow: Path) -> list[str]:
    """The ``run:`` lines of the CI workflow, in order: the commands CI runs on every push."""
    commands = []
    for line in workflow.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*(?:-\s+)?run:\s*(.+?)\s*$", line)
        if match:
            commands.append(match.group(1))
    return commands


def manifest_summary(root: Path, manifest: str, sidecar: str) -> dict[str, Any]:
    """Records per split, and whether the checksum sidecar names the manifest's bytes."""
    path = root / manifest
    if not path.is_file():
        return {"manifest": {"path": manifest, "missing": True}}
    record = file_record(root, manifest)
    splits: Counter[str] = Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            splits[str(json.loads(line).get("split") or "none")] += 1
    side = root / sidecar
    named = side.read_text(encoding="utf-8").split()[0] if side.is_file() else None
    return {
        "manifest": record,
        "sidecar": sidecar,
        "sidecar_matches": named == record.get("sha256"),
        "records_by_split": dict(sorted(splits.items())),
    }


def gate3_acceptance(result_file: Path) -> dict[str, str]:
    """The status of each acceptance criterion as the committed Gate 3 result records it."""
    result = json.loads(result_file.read_text(encoding="utf-8"))
    return {str(item["id"]): str(item["status"]) for item in result.get("acceptance", [])}


def preregistered_production(preregistration: Path) -> dict[str, Any]:
    """The production configuration (recognition thresholds and pipeline policies) the Gate 3 run froze."""
    return dict(json.loads(preregistration.read_text(encoding="utf-8"))["production"])


def recorded_weights(evaluation_inputs: Path, model_id: str) -> dict[str, Any] | None:
    """The weights record of ``model_id`` in a committed evaluation-input record (not hashed again)."""
    record = json.loads(evaluation_inputs.read_text(encoding="utf-8"))
    for model in record.get("models", []):
        if model.get("model_id") == model_id and model.get("weights"):
            return dict(model["weights"])
    return None


def compare_manifests(recorded: Mapping[str, Any], current: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """Differences between two manifests: those of repository evidence (a failure) and those of machine
    evidence (reported only). Volatile fields are skipped."""
    failures: list[str] = []
    for key in sorted(set(recorded) | set(current)):
        if key in VOLATILE:
            continue
        before, after = recorded.get(key), current.get(key)
        if key == "repository" and isinstance(before, Mapping) and isinstance(after, Mapping):
            before = {k: v for k, v in before.items() if k not in VOLATILE_REPOSITORY}
            after = {k: v for k, v in after.items() if k not in VOLATILE_REPOSITORY}
        failures.extend(f"{key}{path}" for path in _differences(before, after))
    machine = [f"machine{path}" for path in _differences(recorded.get("machine"), current.get("machine"))]
    return failures, machine


def _differences(before: Any, after: Any, path: str = "") -> list[str]:
    if isinstance(before, Mapping) and isinstance(after, Mapping):
        found: list[str] = []
        for key in sorted(set(before) | set(after), key=str):
            found.extend(_differences(before.get(key), after.get(key), f"{path}.{key}"))
        return found
    if isinstance(before, Sequence) and isinstance(after, Sequence) and not isinstance(before, str):
        if len(before) != len(after) or isinstance(after, str):
            return [path or "."]
        found = []
        for index, (left, right) in enumerate(zip(before, after, strict=True)):
            found.extend(_differences(left, right, f"{path}[{index}]"))
        return found
    return [] if before == after else [path or "."]
