#!/usr/bin/env python3
"""Make a hand-checking kit for the real answer keys.

For each real sheet it renders the test region of the original PDF in tiles and draws the
current answer key on top: every size label gets a colored box and an arrow to the nearest point
of the beam the key gives it, and that beam is drawn thick in the same color. Size labels the key
says belong to no beam get a magenta box marked NONE, and labels set aside as unclear an orange
box marked UNCLEAR. It also writes checklist.csv, one row per size label, to fill in by hand.

It shows only the answer key, never any method's or LLM's answers, so the check is independent.

With --blind it draws no answers at all, only label and beam ids, and writes blind_sample.csv:
a fixed random sample of BLIND_N scored labels to re-mark from scratch before seeing the key.

Run from backend/:  python -I research/label_matching/check_key.py [--blind]
Output: research/label_matching/data/real/check (or check_blind)
"""

from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from real_extract import PDFS, REAL_SHEETS  # noqa: E402

from app.matching.sheet import is_size_text, load_sheet  # noqa: E402

DATA = HERE / "data" / "real"
DPI = 300
TILE = 220.0  # points per tile side; tiles overlap by OVERLAP points
OVERLAP = 40.0
COLORS = [
    (230, 25, 75),
    (60, 140, 60),
    (0, 100, 220),
    (200, 110, 0),
    (145, 30, 180),
    (0, 150, 150),
    (170, 110, 40),
    (120, 120, 0),
]
# Loudoun's test region is only 80 x 160 points with 0.47 pt beams, so it needs small tiles
# rendered at high resolution (the key was marked at 900-1400 dpi).
OVERRIDES = {"real_loudoun_es_p8": {"dpi": 1500, "tile": 50.0, "overlap": 12.0}}
BLIND_N = 40
PAD = 0.3  # margin rendered around each tile, as a share of the tile side
NONE_COLOR = (255, 0, 255)
UNCLEAR_COLOR = (255, 140, 0)


def font(size: int):
    for name in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def nearest_point(px, py, beam):
    dx, dy = beam.x2 - beam.x1, beam.y2 - beam.y1
    length2 = dx * dx + dy * dy or 1e-9
    t = max(0.0, min(1.0, ((px - beam.x1) * dx + (py - beam.y1) * dy) / length2))
    return beam.x1 + t * dx, beam.y1 + t * dy


def tiles(region, TILE=TILE, OVERLAP=OVERLAP):
    x0, y0, x1, y1 = region
    step = TILE - OVERLAP
    row, y = 0, y0
    while y < y1:
        col, x = 0, x0
        while x < x1:
            yield row, col, pymupdf.Rect(x, y, min(x + TILE, x1), min(y + TILE, y1))
            if x + TILE >= x1:
                break
            x += step
            col += 1
        if y + TILE >= y1:
            break
        y += step
        row += 1


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def inside(rect, px, py):
    return rect.x0 <= px <= rect.x1 and rect.y0 <= py <= rect.y1


def main(out: Path, blind: bool = False):
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    small, big = font(22), font(30)
    for sheet_id, spec in REAL_SHEETS.items():
        opts = OVERRIDES.get(sheet_id, {})
        dpi = opts.get("dpi", DPI)
        tile_args = (opts.get("tile", TILE), opts.get("overlap", OVERLAP))
        scale = dpi / 72
        answers_path = DATA / "answers" / f"{sheet_id}.json"
        if not answers_path.exists():
            continue
        sheet = load_sheet(DATA / "sheets" / f"{sheet_id}.json")
        answers = json.loads(answers_path.read_text())
        unclear = set(answers.get("_unclear") or [])
        beams = {b.id: b for b in sheet.beams}
        size_labels = [lab for lab in sheet.labels if is_size_text(lab.text)]
        color_of = {lab.id: COLORS[i % len(COLORS)] for i, lab in enumerate(size_labels)}
        page = pymupdf.open(PDFS / spec["pdf"])[spec["page"] - 1]
        sheet_dir = out / sheet_id
        sheet_dir.mkdir(exist_ok=True)
        label_tiles: dict[str, list[str]] = {lab.id: [] for lab in size_labels}

        for row, col, core in tiles(spec["region"], *tile_args):
            name = f"r{row}c{col}"
            # Render a margin around the tile so labels and beams near its edge show whole.
            pad = PAD * tile_args[0]
            clip = pymupdf.Rect(core.x0 - pad, core.y0 - pad, core.x1 + pad, core.y1 + pad)
            pix = page.get_pixmap(dpi=dpi, clip=clip)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            # Fade the drawing a little so the overlay stands out, but keep it readable.
            image = Image.blend(image, Image.new("RGB", image.size, (255, 255, 255)), 0.25)
            draw = ImageDraw.Draw(image)

            def at(px, py, clip=clip, scale=scale):
                return ((px - clip.x0) * scale, (py - clip.y0) * scale)

            for beam in sheet.beams:  # every extracted beam, thin, with its id
                draw.line(
                    [at(beam.x1, beam.y1), at(beam.x2, beam.y2)], fill=(120, 160, 255), width=2
                )

            # The tile's own area, without the margin; labels are listed on the tile whose own
            # area holds their center.
            draw.rectangle([*at(core.x0, core.y0), *at(core.x1, core.y1)], outline=(150, 150, 150))
            taken: list[list[float]] = []
            for lab in [lab for lab in size_labels if inside(clip, *lab.center)]:
                if inside(core, *lab.center):
                    label_tiles[lab.id].append(name)
                key = answers.get(lab.id)
                bx0, by0 = at(lab.bbox[0], lab.bbox[1])
                bx1, by1 = at(lab.bbox[2], lab.bbox[3])
                if blind:
                    color, tag = color_of[lab.id], lab.id
                elif lab.id in unclear:
                    color, tag = UNCLEAR_COLOR, f"{lab.id} UNCLEAR"
                elif key is None:
                    color, tag = NONE_COLOR, f"{lab.id} NONE"
                else:
                    color, tag = color_of[lab.id], f"{lab.id}>{key}"
                    beam = beams.get(key)
                    if beam is not None:
                        draw.line([at(beam.x1, beam.y1), at(beam.x2, beam.y2)], fill=color, width=7)
                        cx, cy = lab.center
                        nx, ny = nearest_point(cx, cy, beam)
                        draw.line([at(cx, cy), at(nx, ny)], fill=color, width=4)
                        ex, ey = at(nx, ny)
                        draw.ellipse([ex - 8, ey - 8, ex + 8, ey + 8], fill=color)
                        if not inside(clip, nx, ny):
                            tag += " (beam off tile)"
                draw.rectangle([bx0 - 3, by0 - 3, bx1 + 3, by1 + 3], outline=color, width=4)
                # The id sits in a filled tab in the box's own color, joined to its top-left
                # corner, so on a crowded sheet it cannot be read as a neighbor's.
                tx0, ty0, tx1, ty1 = draw.textbbox((0, 0), tag, font=big)
                tab = [bx0 - 3, by0 - 3 - (ty1 - ty0) - 10, bx0 - 3 + (tx1 - tx0) + 12, by0 - 3]
                draw.rectangle(tab, fill=color)
                draw.text((tab[0] + 6 - tx0, tab[1] + 5 - ty0), tag, fill="white", font=big)
                taken.append(tab)
                taken.append([bx0 - 3, by0 - 3, bx1 + 3, by1 + 3])

            # Beam ids last, in white boxes, at a point along the beam clear of label boxes.
            for beam in sheet.beams:
                tx0, ty0, tx1, ty1 = draw.textbbox((0, 0), beam.id, font=small)
                w, h = tx1 - tx0 + 8, ty1 - ty0 + 6
                spot = None
                for t in (0.5, 0.35, 0.65, 0.2, 0.8, 0.1, 0.9):
                    px, py = at(
                        beam.x1 + t * (beam.x2 - beam.x1), beam.y1 + t * (beam.y2 - beam.y1)
                    )
                    box = [px + 4, py + 4, px + 4 + w, py + 4 + h]
                    if not any(overlaps(box, other) for other in taken):
                        spot = box
                        break
                if spot is None:
                    continue  # no clear spot on this tile; the beam's id shows on another tile
                taken.append(spot)
                draw.rectangle(spot, fill="white", outline=(60, 90, 220), width=1)
                draw.text(
                    (spot[0] + 4 - tx0, spot[1] + 3 - ty0), beam.id, fill=(40, 70, 210), font=small
                )
            image.save(sheet_dir / f"tile_{name}.png")

        # Overview of the whole region with tile outlines.
        region = pymupdf.Rect(*spec["region"])
        ov_dpi = int(72 * 900 / max(region.width, region.height))
        ov_scale = ov_dpi / 72
        pix = page.get_pixmap(dpi=ov_dpi, clip=region)
        overview = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        draw = ImageDraw.Draw(overview)
        for row, col, clip in tiles(spec["region"], *tile_args):
            x, y = (clip.x0 - region.x0) * ov_scale, (clip.y0 - region.y0) * ov_scale
            w, h = clip.width * ov_scale, clip.height * ov_scale
            draw.rectangle([x, y, x + w, y + h], outline=(0, 0, 255), width=1)
            draw.text((x + 3, y + 3), f"r{row}c{col}", fill=(0, 0, 255), font=font(14))
        overview.save(sheet_dir / "overview.png")

        for lab in size_labels:
            key = answers.get(lab.id)
            status = "unclear" if lab.id in unclear else ("none" if key is None else "beam")
            rows.append(
                {
                    "sheet": sheet_id,
                    "label": lab.id,
                    "text": lab.text,
                    "key_beam": key or "",
                    "key_status": status,
                    "tiles": " ".join(label_tiles[lab.id]),
                    "verdict": "",
                    "correct_beam": "",
                    "note": "",
                }
            )

    if blind:
        scored = [r for r in rows if r["key_status"] == "beam"]
        sample = sorted(random.Random(2026).sample(scored, BLIND_N), key=lambda r: r["sheet"])
        rows = [
            {k: r[k] for k in ("sheet", "label", "text", "tiles")} | {"your_beam": "", "note": ""}
            for r in sample
        ]
        name = "blind_sample.csv"
    else:
        name = "checklist.csv"
    with (out / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    if blind:
        print("wrote", out, f"({BLIND_N} labels to re-mark)")
        return
    counts = {}
    for r in rows:
        counts.setdefault(r["sheet"], {}).setdefault(r["key_status"], 0)
        counts[r["sheet"]][r["key_status"]] += 1
    for sheet_id, c in counts.items():
        print(sheet_id, c)
    print("wrote", out)


if __name__ == "__main__":
    blind = "--blind" in sys.argv
    main(DATA / ("check_blind" if blind else "check"), blind)
