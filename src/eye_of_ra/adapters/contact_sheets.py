"""Contact sheets for label review: numbered thumbnail grids plus an index mapping numbers to image ids."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from eye_of_ra.adapters.image_store import ImageStore

_COLUMNS = 4
_ROWS = 3
_TILE = 320
_CAPTION = 28


def write_contact_sheets(
    records: Sequence[dict[str, Any]], store: ImageStore, out_dir: Path, caption_key: str = "landmark_id"
) -> list[Path]:
    """One JPEG per 12 records; each tile shows its running number. Returns the written sheet paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    per_sheet = _COLUMNS * _ROWS
    sheets: list[Path] = []
    index: list[dict[str, Any]] = []
    for sheet_no, start in enumerate(range(0, len(records), per_sheet), start=1):
        batch = records[start : start + per_sheet]
        canvas = Image.new("RGB", (_COLUMNS * _TILE, _ROWS * (_TILE + _CAPTION)), "white")
        draw = ImageDraw.Draw(canvas)
        for offset, record in enumerate(batch):
            number = start + offset + 1
            column, row = offset % _COLUMNS, offset // _COLUMNS
            x, y = column * _TILE, row * (_TILE + _CAPTION)
            try:
                with Image.open(store.path_for(record["image_id"])) as image:
                    thumb = image.convert("RGB")
                    thumb.thumbnail((_TILE - 4, _TILE - 4))
                    canvas.paste(thumb, (x + 2, y + 2))
            except OSError:
                draw.rectangle((x + 2, y + 2, x + _TILE - 2, y + _TILE - 2), outline="red")
            label = str(
                record.get(caption_key) or record.get("distractor_category") or record.get("label_status")
            )
            draw.rectangle((x, y + _TILE, x + _TILE, y + _TILE + _CAPTION), fill="black")
            draw.text((x + 4, y + _TILE + 6), f"#{number} {label[:34]}", fill="white")
            index.append(
                {"number": number, "sheet": sheet_no, "image_id": record["image_id"], "label": label}
            )
        path = out_dir / f"sheet_{sheet_no:02d}.jpg"
        canvas.save(path, format="JPEG", quality=85)
        sheets.append(path)
    (out_dir / "sheet_index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return sheets
