#!/usr/bin/env python3
"""Render a real sheet's test region in tiles, with beam IDs (blue) and size label IDs (red),
so the answers can be marked by eye. Overlays are drawn on the rendered image in the page's
displayed coordinates, so rotated pages work too. Run from backend/ with -I."""

import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from real_extract import PDFS, REAL_SHEETS  # noqa: E402

from app.matching.sheet import is_size_text, load_sheet  # noqa: E402

DPI = 200


def main(sheet_id: str, out: Path, tile: float = 300.0):
    spec = REAL_SHEETS[sheet_id]
    sheet = load_sheet(HERE / "data" / "real" / "sheets" / f"{sheet_id}.json")
    page = pymupdf.open(PDFS / spec["pdf"])[spec["page"] - 1]
    x0, y0, x1, y1 = spec["region"]
    scale = DPI / 72
    out.mkdir(parents=True, exist_ok=True)
    row, y = 0, y0
    while y < y1:
        col, x = 0, x0
        while x < x1:
            clip = pymupdf.Rect(x, y, min(x + tile, x1), min(y + tile, y1))
            pix = page.get_pixmap(dpi=DPI, clip=clip)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            draw = ImageDraw.Draw(image)

            def at(px, py, clip=clip):
                return ((px - clip.x0) * scale, (py - clip.y0) * scale)

            for beam in sheet.beams:
                draw.line([at(beam.x1, beam.y1), at(beam.x2, beam.y2)], fill=(0, 0, 255), width=2)
                mx, my = at((beam.x1 + beam.x2) / 2, (beam.y1 + beam.y2) / 2)
                draw.text((mx + 4, my - 14), beam.id, fill=(0, 0, 255))
            for label in sheet.labels:
                if is_size_text(label.text):
                    bx0, by0 = at(label.bbox[0], label.bbox[1])
                    bx1, by1 = at(label.bbox[2], label.bbox[3])
                    draw.rectangle([bx0, by0, bx1, by1], outline=(255, 0, 0))
                    draw.text((bx1 + 3, by0), label.id, fill=(255, 0, 0))
            image.save(out / f"{sheet_id}_r{row}c{col}.png")
            x += tile
            col += 1
        y += tile
        row += 1


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
