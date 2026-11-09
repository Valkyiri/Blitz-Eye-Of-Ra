"""Read a JSON Lines manifest into ``ManifestLine`` values; unreadable lines are reported, never skipped."""

from __future__ import annotations

import json
from pathlib import Path

from eye_of_ra.domain.records import ManifestLine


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
