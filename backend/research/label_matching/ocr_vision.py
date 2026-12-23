#!/usr/bin/env python3
"""OCR the SDD4 steel plans with Apple Vision (macOS Live Text engine, via `ocrmac`).

Tesseract (OCRmyPDF 17.15.1, Tesseract 5.5.5) found only 10% of the marked labels exactly: it
misses text sitting on linework. Apple Vision on overlapping 1100 px tiles found about 70-77% on
two trial drawings (#250, #444), so it is used here.

Two passes per drawing: the image as is, and the image turned 90 degrees clockwise so text written
up the page reads horizontally. Vision also reads some sideways text in either pass, so both passes
overlap; duplicates (same text, overlapping boxes, from either pass or a tile overlap) are merged,
keeping the more confident one, and each word's angle (0 or 90) is set from its box shape. Vision
returns lines; each line is split into words along its length, with boxes shared out by character
count (vertical lines are read bottom to top). Boxes are in full-size pixels of the original
image, y down.

Writes data/sdd4_scan_test/<number>/ocr_vision.json: a list of
{"text", "x0", "y0", "x1", "y1", "angle", "confidence"}.

Run from backend/:  python research/label_matching/ocr_vision.py [numbers...]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ocrmac import ocrmac
from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE / "data" / "structural_drawing_4_fullsize" / "steel_plans" / "steel"
OUT = HERE / "data" / "sdd4_scan_test"
TILE = 1100
OVERLAP = 200


def starts(n: int) -> list[int]:
    if n <= TILE:
        return [0]
    out = list(range(0, n - TILE, TILE - OVERLAP))
    return out + [n - TILE]


def read_tiles(image: Image.Image) -> list[dict]:
    """Words with boxes in this image's pixels (y down), reading direction left to right."""
    words = []
    for y0 in starts(image.height):
        for x0 in starts(image.width):
            tile = image.crop((x0, y0, x0 + TILE, y0 + TILE))
            tw, th = tile.size
            found = ocrmac.OCR(
                tile, recognition_level="accurate", language_preference=["en-US"]
            ).recognize()
            for text, confidence, (bx, by, bw, bh) in found:
                # Vision boxes are fractions of the tile with the origin at the bottom left.
                lx0, lx1 = x0 + bx * tw, x0 + (bx + bw) * tw
                ly0, ly1 = y0 + (1 - by - bh) * th, y0 + (1 - by) * th
                parts = text.split()
                total = sum(len(p) for p in parts) + max(len(parts) - 1, 0)
                tall = (ly1 - ly0) > (lx1 - lx0)
                at = 0
                for part in parts:
                    a, b = at / total, (at + len(part)) / total
                    if tall:  # vertical line, read bottom to top: the first word is lowest
                        box = (lx0, ly1 - b * (ly1 - ly0), lx1, ly1 - a * (ly1 - ly0))
                    else:
                        box = (lx0 + a * (lx1 - lx0), ly0, lx0 + b * (lx1 - lx0), ly1)
                    words.append(
                        {
                            "text": part,
                            "x0": box[0],
                            "y0": box[1],
                            "x1": box[2],
                            "y1": box[3],
                            "confidence": float(confidence),
                        }
                    )
                    at += len(part) + 1
    return words


def overlap(a: dict, b: dict) -> float:
    w = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
    h = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    if w <= 0 or h <= 0:
        return 0.0
    smaller = min(
        (a["x1"] - a["x0"]) * (a["y1"] - a["y0"]), (b["x1"] - b["x0"]) * (b["y1"] - b["y0"])
    )
    return w * h / smaller if smaller > 0 else 0.0


def dedupe(words: list[dict]) -> list[dict]:
    kept: list[dict] = []
    for w in sorted(words, key=lambda w: -w["confidence"]):
        if not any(k["text"] == w["text"] and overlap(k, w) > 0.5 for k in kept):
            kept.append(w)
    return sorted(kept, key=lambda w: (w["y0"], w["x0"]))


def ocr_drawing(path: Path) -> list[dict]:
    image = Image.open(path).convert("RGB")
    height = image.height
    words = read_tiles(image)
    # Turned 90 degrees clockwise: rotated (xr, yr) came from original (yr, height - xr).
    for w in read_tiles(image.rotate(-90, expand=True)):
        words.append(
            {
                "text": w["text"],
                "x0": w["y0"],
                "x1": w["y1"],
                "y0": height - w["x1"],
                "y1": height - w["x0"],
                "confidence": w["confidence"],
            }
        )
    out = dedupe(words)
    for w in out:
        # Vision reads sideways text in either pass, so the angle comes from the box shape.
        w["angle"] = 90 if (w["y1"] - w["y0"]) > (w["x1"] - w["x0"]) else 0
        for k in ("x0", "y0", "x1", "y1"):
            w[k] = round(w[k], 1)
        w["confidence"] = round(w["confidence"], 3)
    return out


def main() -> None:
    numbers = sys.argv[1:] or sorted(p.name for p in OUT.iterdir() if p.name.isdigit())
    for n in numbers:
        path = next(SRC.glob(f"{n}_*.jpg"))
        words = ocr_drawing(path)
        (OUT / n / "ocr_vision.json").write_text(json.dumps(words, indent=0))
        print(n, len(words), "words", flush=True)


if __name__ == "__main__":
    main()
