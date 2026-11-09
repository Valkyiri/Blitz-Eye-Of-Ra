"""Read a JSON Lines manifest into ``ManifestLine`` values (unreadable lines are reported, never skipped) and
write manifests back with a sibling SHA-256 file."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from eye_of_ra.domain.records import ManifestLine

MANIFEST_SHA256_FILE = "MANIFEST_SHA256"


def read_manifest_lines(path: Path) -> list[ManifestLine]:
    lines: list[ManifestLine] = []
    with path.open(encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                data = json.loads(stripped)
            except json.JSONDecodeError as exc:
                lines.append(ManifestLine(line_no, None, f"invalid JSON: {exc.msg} (column {exc.colno})"))
                continue
            if not isinstance(data, dict):
                lines.append(ManifestLine(line_no, None, "record is not a JSON object"))
                continue
            lines.append(ManifestLine(line_no, data))
    return lines


def read_manifest_records(path: Path) -> list[dict[str, Any]]:
    """Raw records for tooling; raises on any unreadable line (validation is the CLI's job)."""
    records: list[dict[str, Any]] = []
    for line in read_manifest_lines(path):
        if line.data is None:
            raise ValueError(f"{path}: line {line.line_no}: {line.error}")
        records.append(dict(line.data))
    return records


def write_manifest(path: Path, records: Iterable[Mapping[str, Any]]) -> str:
    """Write records as sorted-key JSON Lines plus a ``MANIFEST_SHA256`` file; returns the digest.

    Bytes are written explicitly (UTF-8, LF line endings on every platform) and the digest is computed from
    exactly those bytes, so ``sha256sum manifest.jsonl`` agrees with ``MANIFEST_SHA256`` on Windows and Linux.
    Text-mode writes would turn ``\\n`` into ``\\r\\n`` on Windows and silently break that agreement.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records)
    data = payload.encode("utf-8")
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    (path.parent / MANIFEST_SHA256_FILE).write_bytes(f"{digest}  {path.name}\n".encode())
    return digest
