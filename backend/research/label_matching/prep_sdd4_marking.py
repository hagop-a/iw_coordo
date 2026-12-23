#!/usr/bin/env python3
"""Prepare the 37 SDD4 steel plans for label-to-beam marking.

For each steel drawing, writes to data/sdd4_scan_test/<number>/:
  overview.png  the whole sheet, shrunk, beam boxes outlined (for finding your way)
  tile_rC.png   overlapping full-resolution crops with every beam box numbered B1, B2, ...
  tile_rC_clean.jpg  the same crop with no marks, for reading labels the numbers cover
  beams.csv     beam id, box [x, y, w, h] in full-size pixels, uncertain flag, which tiles show it

Beam boxes come from `_annotations_completed.coco.json` (original plus 106 added boxes).
Uncertain boxes are numbered like the others and flagged in beams.csv.

Run from backend/:  python research/label_matching/prep_sdd4_marking.py
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SRC = HERE / "data" / "structural_drawing_4_fullsize"
OUT = HERE / "data" / "sdd4_scan_test"
TILE = 1100  # tile side in full-size pixels; under the 1568 px a vision model reads natively
OVERLAP = 200


def tiles(width: int, height: int):
    def starts(n):
        if n <= TILE:
            return [0]
        step = TILE - OVERLAP
        out = list(range(0, n - TILE, step))
        return out + [n - TILE]

    for r, y in enumerate(starts(height)):
        for c, x in enumerate(starts(width)):
            yield r + 1, c + 1, x, y


def main():
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 15)
    with open(SRC / "drawing_types.csv") as f:
        rows = [r for r in csv.DictReader(f) if r["type"] == "steel"]
    coco = {
        s: json.loads((SRC / s / "_annotations_completed.coco.json").read_text())
        for s in ("train", "valid", "test")
    }
    for row in rows:
        data = coco[row["split"]]
        image = next(i for i in data["images"] if i["file_name"] == row["file"])
        beams = [
            a for a in data["annotations"] if a["image_id"] == image["id"] and a["category_id"] == 1
        ]
        # Number beams top to bottom, then left to right, so neighbors get nearby numbers.
        beams.sort(key=lambda a: (round(a["bbox"][1] / 60), a["bbox"][0]))
        folder = OUT / row["number"]
        folder.mkdir(parents=True, exist_ok=True)
        sheet = Image.open(SRC / row["split"] / row["file"]).convert("RGB")
        w, h = sheet.size

        placements = {}
        for r, c, x0, y0 in tiles(w, h):
            tile = sheet.crop((x0, y0, min(x0 + TILE, w), min(y0 + TILE, h))).copy()
            tile.save(folder / f"tile_r{r}c{c}_clean.jpg", quality=92)
            draw = ImageDraw.Draw(tile)
            for n, a in enumerate(beams, 1):
                x, y, bw, bh = a["bbox"]
                # The number goes near one end of the beam, not the middle, where labels sit.
                if bw >= bh:
                    cx, cy = x + min(bw * 0.12, 40) - x0, y + bh / 2 - y0
                else:
                    cx, cy = x + bw / 2 - x0, y + min(bh * 0.12, 40) - y0
                if not (0 <= cx < tile.width and 0 <= cy < tile.height):
                    continue
                colour = (255, 140, 0) if a.get("uncertain") else (220, 0, 0)
                draw.rectangle([x - x0, y - y0, x + bw - x0, y + bh - y0], outline=colour, width=2)
                tag = f"B{n}"
                tw = draw.textlength(tag, font=font)
                draw.rectangle([cx - tw / 2 - 1, cy - 8, cx + tw / 2 + 1, cy + 8], fill=colour)
                draw.text((cx - tw / 2, cy - 8), tag, fill="white", font=font)
                placements.setdefault(n, []).append(f"r{r}c{c}")
            tile.save(folder / f"tile_r{r}c{c}.png")

        overview = sheet.copy()
        draw = ImageDraw.Draw(overview)
        for a in beams:
            x, y, bw, bh = a["bbox"]
            draw.rectangle([x, y, x + bw, y + bh], outline=(220, 0, 0), width=4)
        for r, c, x0, y0 in tiles(w, h):
            draw.rectangle([x0, y0, x0 + TILE, y0 + TILE], outline=(0, 120, 255), width=3)
            draw.text((x0 + 10, y0 + 10), f"r{r}c{c}", fill=(0, 120, 255), font=font)
        overview.thumbnail((1500, 1500))
        overview.save(folder / "overview.png")

        with open(folder / "beams.csv", "w", newline="") as f:
            out = csv.writer(f)
            out.writerow(["beam", "x", "y", "w", "h", "uncertain", "tiles"])
            for n, a in enumerate(beams, 1):
                out.writerow(
                    [f"B{n}", *(round(v) for v in a["bbox"]), int(bool(a.get("uncertain")))]
                    + [" ".join(placements.get(n, []))]
                )
        print(row["number"], row["split"], f"{w}x{h}", len(beams), "beams", flush=True)


if __name__ == "__main__":
    main()
