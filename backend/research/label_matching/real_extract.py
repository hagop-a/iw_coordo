#!/usr/bin/env python3
"""Turn a region of a real framing plan PDF into the shared label-matching format.

The test region on each sheet was fixed before any method was run on it. Beams are the solid
lines of the sheet's beam stroke width (found by looking at the sheet, recorded in REAL_SHEETS),
with collinear pieces that nearly touch joined into one. Every other line is kept as a thin line,
so leader lines can be found. Text comes from the PDF's text layer, one item per text line.

The PDFs stay outside the repository (data/ is git-ignored); see data/real_pdfs/SOURCES.md.

Run from backend/:  python -I research/label_matching/real_extract.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from app.matching.sheet import Beam, Label, Line, Sheet  # noqa: E402

PDFS = HERE / "data" / "real_pdfs"
OUT = HERE / "data" / "real"

REAL_SHEETS = {
    "real_nist_office_p30": {
        "pdf": "nist_office.pdf",
        "page": 30,
        "beam_widths": [1.44],
        # Grid lines 1 to 3, full height (rows E to A).
        "region": [480, 230, 1060, 1370],
    },
    "real_new_smith_p17": {
        "pdf": "new_smith_ms.pdf",
        "page": 17,
        "beam_widths": [1.32],
        # This sheet leaves a deliberate 7-8 point break between members along one line, so
        # only pieces closer than that are joined.
        "join_gap": 3.0,
        # The lower wing of Zone E, grid lines 11 to 20.
        "region": [1332, 972, 2070, 1854],
    },
    "real_osu_medical_p10": {
        "pdf": "osu_medical.pdf",
        "page": 10,
        "beam_widths": [1.92],
        # Grid lines E to C, rows 4 to 1.
        "region": [400, 500, 990, 1380],
    },
    "real_woodbridge_hs_p40": {
        "pdf": "woodbridge_hs.pdf",
        "page": 40,
        "beam_widths": [1.8],
        # Like New Smith, members along one line are separated by 7-10 point breaks.
        "join_gap": 3.0,
        # The angled wing on the right of Area C.
        "region": [1790, 250, 2340, 1150],
    },
    "real_loudoun_es_p8": {
        "pdf": "loudoun_es.pdf",
        "page": 8,
        "beam_widths": [0.47],
        # Beams stop 3-4 pt short of each girder they frame into; a wider gap joins them.
        "join_gap": 2.0,
        # Infill beams here are drawn 3.7-17 pt long; at the default limit they would be dropped.
        "min_beam": 3.0,
        # A fixed rectangular excerpt of Area D, around grids 16-13 and rows L-J.
        # Chosen from the sheet layout before running any matcher.
        "region": [152, 482, 232, 642],
    },
}
MIN_BEAM = 24.0  # points; shorter strokes are symbols, not beams
JOIN_GAP = 8.0  # collinear beam pieces closer than this are one beam
MARGIN = 120.0  # beams and lines this far outside the region still compete for its labels


def _segments(page, widths: list[float]):
    beams, thin = [], []
    for drawing in page.get_drawings():
        width = round(drawing.get("width") or 0.0, 2)
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            # Into the page as displayed (a no-op on pages that are not rotated).
            a, b = item[1] * page.rotation_matrix, item[2] * page.rotation_matrix
            segment = (a.x, a.y, b.x, b.y)
            if any(abs(width - w) < 0.01 for w in widths):
                beams.append(segment)
            elif math.hypot(b.x - a.x, b.y - a.y) > 2:
                thin.append(segment)
    return beams, thin


def _join(segments, join_gap: float = JOIN_GAP):
    """Join collinear pieces of one beam drawn as several strokes."""
    items = []
    for x1, y1, x2, y2 in segments:
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180
        items.append([x1, y1, x2, y2, angle])
    merged = True
    while merged:
        merged = False
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if abs(a[4] - b[4]) > 1.5 and abs(abs(a[4] - b[4]) - 180) > 1.5:
                    continue
                points = [(a[0], a[1]), (a[2], a[3]), (b[0], b[1]), (b[2], b[3])]
                ux, uy = math.cos(math.radians(a[4])), math.sin(math.radians(a[4]))
                # Same line: b's ends lie within a point of a's line.
                off = [abs((px - a[0]) * uy - (py - a[1]) * ux) for px, py in points[2:]]
                if max(off) > 1.0:
                    continue
                proj = [(px - a[0]) * ux + (py - a[1]) * uy for px, py in points]
                a_lo, a_hi = sorted(proj[:2])
                b_lo, b_hi = sorted(proj[2:])
                if b_lo - a_hi > join_gap or a_lo - b_hi > join_gap:
                    continue
                lo, hi = min(a_lo, b_lo), max(a_hi, b_hi)
                items[i] = [a[0] + lo * ux, a[1] + lo * uy, a[0] + hi * ux, a[1] + hi * uy, a[4]]
                items.pop(j)
                merged = True
                break
            if merged:
                break
    return [tuple(item[:4]) for item in items]


def _near(box, region, margin):
    x0, y0, x1, y1 = region
    return (
        box[2] >= x0 - margin
        and box[0] <= x1 + margin
        and box[3] >= y0 - margin
        and box[1] <= y1 + margin
    )


def extract(sheet_id: str, spec: dict) -> Sheet:
    document = pymupdf.open(PDFS / spec["pdf"])
    page = document[spec["page"] - 1]
    region = spec["region"]
    raw_beams, thin = _segments(page, spec["beam_widths"])
    beams = []
    for x1, y1, x2, y2 in _join(raw_beams, spec.get("join_gap", JOIN_GAP)):
        if math.hypot(x2 - x1, y2 - y1) < spec.get("min_beam", MIN_BEAM):
            continue
        box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if _near(box, region, MARGIN):
            beams.append((x1, y1, x2, y2))
    lines = []
    for x1, y1, x2, y2 in thin:
        box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if _near(box, region, MARGIN):
            lines.append(Line(x1, y1, x2, y2))

    labels = []
    seen = set()
    text = page.get_text("dict")
    for block in text["blocks"]:
        for line in block.get("lines", []):
            content = " ".join(span["text"].strip() for span in line["spans"]).strip()
            content = " ".join(content.split())
            if not content:
                continue
            box = tuple(pymupdf.Rect(line["bbox"]) * page.rotation_matrix)
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            if not (region[0] <= cx <= region[2] and region[1] <= cy <= region[3]):
                continue
            turned = pymupdf.Point(line["dir"]) * page.rotation_matrix
            origin = pymupdf.Point(0, 0) * page.rotation_matrix
            dx, dy = turned.x - origin.x, turned.y - origin.y
            angle = round(math.degrees(math.atan2(-dy, dx))) % 180
            size = max(span["size"] for span in line["spans"])
            key = (content, tuple(round(v, 1) for v in box))
            if key in seen:
                continue  # Some CAD exports draw text twice to make it look bold.
            seen.add(key)
            labels.append((content, box, size, float(angle)))

    # IDs in reading order are fine here: the answers are marked by hand, not generated.
    sheet = Sheet(
        sheet_id=sheet_id,
        labels=[
            Label(f"L{i + 1}", content, box, round(size, 2), angle)
            for i, (content, box, size, angle) in enumerate(labels)
        ],
        beams=[Beam(f"B{i + 1}", *b) for i, b in enumerate(beams)],
        lines=lines,
        meta={"style": "real", "source": spec["pdf"], "page": spec["page"], "region": region},
    )
    return sheet


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sheets").mkdir(exist_ok=True)
    for sheet_id, spec in REAL_SHEETS.items():
        sheet = extract(sheet_id, spec)
        (OUT / "sheets" / f"{sheet_id}.json").write_text(json.dumps(sheet.to_json()))
        print(
            f"{sheet_id}: {len(sheet.labels)} text lines, {len(sheet.beams)} beams, "
            f"{len(sheet.lines)} thin lines"
        )


if __name__ == "__main__":
    main()
