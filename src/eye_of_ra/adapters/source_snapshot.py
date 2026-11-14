"""Provenance of a run: which commit the working tree is based on, and exactly which source ran.

A report that records only ``git rev-parse HEAD`` names the commit the working tree was *based on*. When the
tree holds uncommitted work, as during a milestone, that commit does not contain the code that produced the
numbers. This module therefore records two separate things:

- the **base commit** and whether the source differs from it;
- a **source snapshot**: a SHA-256 fingerprint over every source and test file as it stood on disk, tracked
  or not (new files of an uncommitted milestone included; ignored files such as caches excluded), with the
  per-file hashes it was computed from, so that the snapshot can be compared later with any tree, for
  example the commit that finally holds the work.

The fingerprint is the SHA-256 of the lines ``<sha256 of the file's bytes>  <posix path>`` of every listed
file, sorted by path and each ended by a newline.

A check names a file whose bytes differ from the record only by their line endings (CRLF against LF: the
bytes with one convention exchanged for the other hash exactly to the recorded value) apart from a real
change (Milestone 12): the repository stores LF (``.gitattributes``), a clean checkout writes LF, and a tool
on Windows may have written CRLF into the working tree from which a record was taken.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

SNAPSHOT_PATHS: Final = ("src", "tests", "pyproject.toml", "uv.lock")
"""What the source snapshot covers: the package, its tests and the dependency definitions."""
METHOD: Final = (
    "SHA-256 over the lines '<sha256 of file bytes>  <posix path>\\n' of every listed file, sorted by path"
)
_GIT_LISTING: Final = "git ls-files --cached --others --exclude-standard (tracked and untracked, not ignored)"
_WALK_LISTING: Final = "directory walk without __pycache__ and *.pyc (git unavailable)"
_GIT_TIMEOUT: Final = 30


@dataclass(frozen=True, slots=True)
class SourceSnapshot:
    """The files of a source tree with their hashes, and the fingerprint over them."""

    sha256: str
    files: tuple[tuple[str, str], ...]
    """(posix path, SHA-256 of the file's bytes), sorted by path."""
    paths: tuple[str, ...]
    listing: str

    def summary(self) -> dict[str, Any]:
        """What a report embeds: the fingerprint and how it was made, without the per-file list."""
        return {
            "sha256": self.sha256,
            "files": len(self.files),
            "paths": list(self.paths),
            "listing": self.listing,
            "method": METHOD,
        }

    def manifest(self) -> dict[str, Any]:
        """The full record, with every file's hash, from which the fingerprint can be recomputed."""
        return {**self.summary(), "file_sha256": dict(self.files)}


def fingerprint(root: Path, files: Sequence[str]) -> tuple[str, tuple[tuple[str, str], ...]]:
    """The fingerprint of ``files`` (paths relative to ``root``) and the per-file hashes behind it."""
    entries = tuple(
        (Path(name).as_posix(), hashlib.sha256((root / name).read_bytes()).hexdigest())
        for name in sorted(set(files), key=lambda item: Path(item).as_posix())
    )
    return combine_hashes(entries), entries


def combine_hashes(entries: Sequence[tuple[str, str]]) -> str:
    """One SHA-256 over (posix path, file hash) pairs: the lines ``<hash>  <path>`` sorted by path. The
    source snapshot and the evaluation-input fingerprints are both built this way, from different files."""
    ordered = sorted(entries)
    lines = "".join(f"{digest}  {name}\n" for name, digest in ordered)
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def snapshot_files(root: Path, paths: Sequence[str] = SNAPSHOT_PATHS) -> tuple[list[str], str]:
    """The files under ``paths`` that belong to the source: tracked ones and new untracked ones, never
    ignored ones. Falls back to walking the directories when git cannot be asked."""
    listed = _git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", *paths)
    if listed is not None:
        names = {name for name in listed.split("\0") if name and (root / name).is_file()}
        return sorted(names), _GIT_LISTING
    found: set[str] = set()
    for entry in paths:
        target = root / entry
        candidates = [target] if target.is_file() else sorted(target.rglob("*")) if target.is_dir() else []
        for candidate in candidates:
            if candidate.is_file() and "__pycache__" not in candidate.parts and candidate.suffix != ".pyc":
                found.add(candidate.relative_to(root).as_posix())
    return sorted(found), _WALK_LISTING


def take_snapshot(root: Path, paths: Sequence[str] = SNAPSHOT_PATHS) -> SourceSnapshot:
    files, listing = snapshot_files(root, paths)
    digest, entries = fingerprint(root, files)
    return SourceSnapshot(digest, entries, tuple(paths), listing)


def run_provenance(root: Path, paths: Sequence[str] = SNAPSHOT_PATHS) -> dict[str, Any]:
    """What a report records about the code that produced it. ``base_commit`` is the commit the working
    tree is based on; it identifies the code that ran only when ``source_matches_base_commit`` is true.
    Otherwise the source snapshot is the identification."""
    base = (_git(root, "rev-parse", "HEAD") or "").strip() or None
    changed = _git(root, "status", "--porcelain", "--", *paths)
    matches = None if base is None or changed is None else not changed.strip()
    if matches:
        note = "The source is the base commit: the commit identifies the code that ran."
    elif matches is None:
        note = "git could not be asked: only the source snapshot identifies the code that ran."
    else:
        note = (
            "The working tree held uncommitted source changes on top of the base commit. The base commit "
            "does NOT contain the code that ran; the source snapshot identifies it."
        )
    return {
        "base_commit": base,
        "source_matches_base_commit": matches,
        "note": note,
        "source_snapshot": take_snapshot(root, paths).summary(),
    }


LINE_ENDINGS_ONLY: Final = "line endings only:"
"""Prefix of a difference that is not one: the bytes differ from the record only by CRLF against LF."""
TEXT_SUFFIXES: Final = frozenset(
    {
        ".py",
        ".pyi",
        ".typed",
        ".json",
        ".jsonl",
        ".md",
        ".txt",
        ".toml",
        ".lock",
        ".yml",
        ".yaml",
        ".cfg",
        ".csv",
    }
    | {".html", ".js", ".css", ".svg"}
)
"""The only files a difference of line endings may be found in. A binary file (an array, an image, weights)
never is: exchanging bytes 13 and 10 in it is corruption, not a convention."""


def line_endings_only(path: Path, recorded_sha256: str) -> bool:
    """Whether ``path`` is a text file (``TEXT_SUFFIXES``, no NUL byte, no carriage return outside a CRLF
    pair) whose text, written with LF or with CRLF line endings, has exactly the recorded SHA-256."""
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return False
    try:
        data = path.read_bytes()
    except OSError:
        return False
    crlf, lf, cr = bytes((13, 10)), bytes((10,)), bytes((13,))
    unix = data.replace(crlf, lf)
    if bytes((0,)) in data or cr in unix:  # a stray carriage return changes the text itself
        return False
    return recorded_sha256 in {
        hashlib.sha256(unix).hexdigest(),
        hashlib.sha256(unix.replace(lf, crlf)).hexdigest(),
    }


def changed_lines(before: Mapping[str, str], now: Mapping[str, str], root: Path | None) -> list[str]:
    """One line per file whose hash changed; with ``root``, a change of line endings only is named as such."""
    lines = []
    for name in sorted(before.keys() & now.keys()):
        if before[name] == now[name]:
            continue
        if root is not None and line_endings_only(root / name, before[name]):
            lines.append(f"{LINE_ENDINGS_ONLY} {name}")
        else:
            lines.append(f"changed: {name}")
    return lines


def compare(recorded: Mapping[str, Any], current: SourceSnapshot, root: Path | None = None) -> list[str]:
    """Differences between a recorded manifest and the current tree, one line per file; empty when the
    trees are the same. With ``root``, a file that differs only by its line endings is named as such."""
    before = {str(name): str(digest) for name, digest in dict(recorded.get("file_sha256", {})).items()}
    now = dict(current.files)
    lines = changed_lines(before, now, root)
    lines += [f"missing now: {name}" for name in sorted(before.keys() - now.keys())]
    lines += [f"new now: {name}" for name in sorted(now.keys() - before.keys())]
    if not lines and recorded.get("sha256") != current.sha256:
        lines.append("the recorded fingerprint does not match its own file list")
    return lines


def git_output(root: Path, *arguments: str) -> str | None:
    """Standard output of a git command run in ``root``; ``None`` when git is missing or the command
    fails (a non-zero exit is how ``check-ignore`` says "not ignored")."""
    return _git(root, *arguments)


def _git(root: Path, *arguments: str) -> str | None:
    try:
        result = subprocess.run(  # noqa: S603 - fixed git subcommands, no shell
            ["git", "-C", str(root), *arguments],  # noqa: S607 - git resolved on PATH, as the CI runner does
            capture_output=True,
            check=False,
            timeout=_GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", errors="replace")
