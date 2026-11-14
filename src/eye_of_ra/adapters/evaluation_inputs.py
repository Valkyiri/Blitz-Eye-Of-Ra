"""Fingerprint of the *inputs* of an evaluation, as distinct from the fingerprint of the code that ran.

``source_snapshot`` answers "which code ran?" (``src``, ``tests``, dependency definitions). The numbers of an
evaluation depend just as much on what that code read. This module answers "which data did it read?", in
three layers that are never mixed with the source fingerprint or with each other:

1. **repository inputs**: files held in the repository (registry, slice specifications, manifests and their
   checksum sidecars, text corpus, source catalogue, evaluation sets). Anyone with the repository can
   recompute their fingerprint;
2. **build artifacts**: machine-local, git-ignored files derived from layer 1 together with the images and
   the model weights (gallery index, calibration, embedding cache). They are hashed because the evaluation
   reads them, but they cannot be rebuilt from the repository alone;
3. **models**: identified, not hashed. A model is named by its identifier and by the weights checksum that
   was recorded when the artifacts were built; hashing the weights file again would add nothing.

Each layer has its own SHA-256, computed like the source fingerprint (over the lines ``<sha256 of file
bytes>  <posix path>``, sorted by path); every file is also listed with its own hash, size and git state.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from eye_of_ra.adapters.source_snapshot import changed_lines, combine_hashes, git_output

REPOSITORY: Final = "repository_inputs"
ARTIFACTS: Final = "build_artifacts"
LAYERS: Final = (REPOSITORY, ARTIFACTS)
KIND: Final = (
    "Evaluation inputs: the data an evaluation reads. This is NOT the source-code fingerprint, which is "
    "recorded separately as the source snapshot."
)
METHOD: Final = (
    "Per layer and per group: SHA-256 over the lines '<sha256 of file bytes>  <posix path>\\n' of the files, "
    "sorted by path. Models are identified by recorded identifiers and are not hashed here."
)
_LAYER_NOTES: Final = {
    REPOSITORY: "Files held in the repository; the fingerprint can be recomputed from any copy of it.",
    ARTIFACTS: (
        "Machine-local, git-ignored build outputs derived from the repository inputs, the images and the "
        "model weights. They cannot be rebuilt from the repository alone."
    ),
}
TRACKED_UNCHANGED: Final = "tracked, identical to the base commit"
TRACKED_CHANGED: Final = "tracked, changed since the base commit"
UNTRACKED: Final = "untracked (not in the base commit)"
IGNORED: Final = "git-ignored (machine-local)"
UNKNOWN: Final = "unknown (git could not be asked)"
_CHUNK: Final = 1 << 20


@dataclass(frozen=True, slots=True)
class InputGroup:
    """Files of one kind that an evaluation reads. ``sidecars`` pairs a file with the checksum file that
    is kept beside it (``manifest.jsonl`` and ``MANIFEST_SHA256``)."""

    name: str
    description: str
    layer: str
    files: tuple[Path, ...]
    sidecars: tuple[tuple[Path, Path], ...] = ()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(_CHUNK):
            digest.update(block)
    return digest.hexdigest()


def label(root: Path, path: Path) -> str:
    """The path as it is recorded: relative to the repository when it lies inside it."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def git_state(root: Path, name: str) -> str:
    """How a file stands with respect to the base commit."""
    listed = git_output(root, "ls-files", "--", name)
    if listed is None:
        return UNKNOWN
    if listed.strip():
        changed = git_output(root, "status", "--porcelain", "--", name)
        return TRACKED_CHANGED if changed and changed.strip() else TRACKED_UNCHANGED
    ignored = git_output(root, "check-ignore", "--", name)
    return IGNORED if ignored and ignored.strip() else UNTRACKED


def fingerprint_inputs(
    root: Path,
    groups: Sequence[InputGroup],
    models: Sequence[Mapping[str, Any]] = (),
    checks: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The manifest of evaluation inputs: every file with its hash, a fingerprint per group and per layer,
    the models by identifier, and consistency checks (the given ones plus one per checksum sidecar).
    A listed file that does not exist is reported under ``missing`` and makes the manifest incomplete."""
    layers: dict[str, dict[str, Any]] = {
        layer: {"note": _LAYER_NOTES[layer], "sha256": None, "files": 0, "groups": {}} for layer in LAYERS
    }
    hashes: dict[str, list[tuple[str, str]]] = {layer: [] for layer in LAYERS}
    missing: list[str] = []
    found_checks: list[dict[str, Any]] = [dict(check) for check in checks]
    for group in groups:
        entries: dict[str, dict[str, Any]] = {}
        for path in group.files:
            name = label(root, path)
            if not path.is_file():
                missing.append(name)
                continue
            entries[name] = {
                "sha256": file_sha256(path),
                "bytes": path.stat().st_size,
                "git": git_state(root, name),
            }
        pairs = sorted((name, entry["sha256"]) for name, entry in entries.items())
        hashes[group.layer].extend(pairs)
        layers[group.layer]["groups"][group.name] = {
            "description": group.description,
            "sha256": combine_hashes(pairs) if pairs else None,
            "files": entries,
        }
        for target, sidecar in group.sidecars:
            found_checks.append(_sidecar_check(root, target, sidecar))
    everything: list[tuple[str, str]] = []
    for layer in LAYERS:
        pairs = sorted(set(hashes[layer]))
        layers[layer]["sha256"] = combine_hashes(pairs) if pairs else None
        layers[layer]["files"] = len(pairs)
        everything.extend(pairs)
    return {
        "kind": KIND,
        "method": METHOD,
        "sha256": combine_hashes(sorted(set(everything))) if everything else None,
        "files": len(set(everything)),
        "complete": not missing,
        "missing": sorted(missing),
        REPOSITORY: layers[REPOSITORY],
        ARTIFACTS: layers[ARTIFACTS],
        "models": [dict(model) for model in models],
        "checks": found_checks,
        "checks_ok": all(bool(check.get("ok")) for check in found_checks),
    }


def _sidecar_check(root: Path, target: Path, sidecar: Path) -> dict[str, Any]:
    """A checksum sidecar holds the SHA-256 of the file beside it (``sha256sum`` layout)."""
    name = f"checksum sidecar {label(root, sidecar)} matches {label(root, target)}"
    if not target.is_file() or not sidecar.is_file():
        return {"check": name, "ok": False, "detail": "file or sidecar missing"}
    recorded = sidecar.read_text(encoding="utf-8").split()
    actual = file_sha256(target)
    ok = bool(recorded) and recorded[0].lower() == actual
    return {"check": name, "ok": ok, "detail": actual if ok else f"sidecar {recorded[:1]}, file {actual}"}


def summary(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """What a report embeds at run time: the fingerprints and the model identifiers, without the per-file
    lists (those are in the manifest written by ``evaluation-inputs``)."""
    return {
        "kind": manifest["kind"],
        "sha256": manifest["sha256"],
        "files": manifest["files"],
        "complete": manifest["complete"],
        "checks_ok": manifest["checks_ok"],
        **{
            layer: {
                "sha256": manifest[layer]["sha256"],
                "files": manifest[layer]["files"],
                "groups": {name: group["sha256"] for name, group in manifest[layer]["groups"].items()},
            }
            for layer in LAYERS
        },
        "models": manifest["models"],
    }


def file_hashes(manifest: Mapping[str, Any]) -> dict[str, str]:
    """path -> SHA-256 of every file a manifest lists, over both layers."""
    return {
        name: str(entry["sha256"])
        for layer in LAYERS
        for group in manifest[layer]["groups"].values()
        for name, entry in group["files"].items()
    }


def compare_inputs(
    recorded: Mapping[str, Any], current: Mapping[str, Any], root: Path | None = None
) -> list[str]:
    """Differences between a recorded input manifest and the current inputs, one line per file or model
    identifier; empty when they are the same. With ``root``, a file that differs only by its line endings is
    named as such (``source_snapshot.LINE_ENDINGS_ONLY``)."""
    before, now = file_hashes(recorded), file_hashes(current)
    lines = changed_lines(before, now, root)
    lines += [f"missing now: {name}" for name in sorted(before.keys() - now.keys())]
    lines += [f"new now: {name}" for name in sorted(now.keys() - before.keys())]
    if list(recorded.get("models", [])) != list(current.get("models", [])):
        lines.append("changed: model identifiers")
    if not lines and recorded.get("sha256") != current.get("sha256"):
        lines.append("the recorded fingerprint does not match its own file list")
    return lines
