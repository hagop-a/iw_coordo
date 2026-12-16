#!/usr/bin/env python3
"""Render a real sheet's test region in tiles, with beam IDs (blue) and size label IDs (red),
so the answers can be marked by eye. Run from backend/ with -I."""

import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from real_extract import PDFS, REAL_SHEETS  # noqa: E402

from app.matching.sheet import is_size_text, load_sheet  # noqa: E402


def main(sheet_id: str, out: Path, tile: float = 300.0):
    spec = REAL_SHEETS[sheet_id]
    sheet = load_sheet(HERE / "data" / "real" / "sheets" / f"{sheet_id}.json")
    doc = pymupdf.open(PDFS / spec["pdf"])
    page = doc[spec["page"] - 1]
    shape = page.new_shape()
    for beam in sheet.beams:
        shape.draw_line((beam.x1, beam.y1), (beam.x2, beam.y2))
    shape.finish(color=(0, 0, 1), width=0.8)
    for label in sheet.labels:
        if is_size_text(label.text):
            shape.draw_rect(pymupdf.Rect(label.bbox))
    shape.finish(color=(1, 0, 0), width=0.5)
    shape.commit()
    for beam in sheet.beams:
        mx, my = (beam.x1 + beam.x2) / 2, (beam.y1 + beam.y2) / 2
        page.insert_text((mx + 2, my - 2), beam.id, fontsize=6, color=(0, 0, 1))
    for label in sheet.labels:
        if is_size_text(label.text):
            x0, y0, x1, y1 = label.bbox
            page.insert_text((x1 + 1, y0 + 5), label.id, fontsize=6, color=(1, 0, 0))
    x0, y0, x1, y1 = spec["region"]
    out.mkdir(parents=True, exist_ok=True)
    row = 0
    y = y0
    while y < y1:
        x, col = x0, 0
        while x < x1:
            clip = pymupdf.Rect(x, y, min(x + tile, x1), min(y + tile, y1))
            page.get_pixmap(dpi=200, clip=clip).save(out / f"{sheet_id}_r{row}c{col}.png")
            x += tile
            col += 1
        y += tile
        row += 1


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
