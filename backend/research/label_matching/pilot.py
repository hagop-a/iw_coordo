#!/usr/bin/env python3
"""Reproduce the pilot: move only the size labels on the sample framing plans, then read them back.

The sample design set has 129 members on three levels. Each is redrawn exactly as the generator
draws it, except for where its labels sit. Coordo's real PDF reader then reads the sheets, and each
member's size is scored against the design: correct, wrong (another member's size), or not read.

Run from backend/:  python research/label_matching/pilot.py
"""

import random
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND.parent / "sample_data"))

import drawings as gen  # noqa: E402

from app.domain.enums import DrawingRole  # noqa: E402
from app.parsers.drawings import DrawingFile, parse_drawing_pdf  # noqa: E402

# Placements from the pilot. "offset" is the gap from the beam to the label's near edge, in points;
# 6 is the generator's own.
PLACEMENTS = {
    "sample style": None,
    "same distance, random spot": 6.0,
    "21 points away, random spot": 21.0,
}


def draw_member(page, member, labels, offset, rng):
    x1, y1 = gen.to_page(member.x1, member.y1)
    x2, y2 = gen.to_page(member.x2, member.y2)
    page.line(x1, y1, x2, y2, width=2.5 if member.kind == "G" else 1.5)
    for index, label in enumerate(labels):
        if member.y1 == member.y2:
            width = gen.text_width(label, 8)
            x = rng.uniform(min(x1, x2), max(x1, x2) - width)
            # Text sits on its baseline; descenders take about 2 points below it.
            page.text(x, y1 + offset + 2 + 10 * (len(labels) - 1 - index), label)
        else:
            y = rng.uniform(min(y1, y2), max(y1, y2) - 10 * len(labels))
            page.text(x1 + offset, y - 10 * index, label)


def sheets(offset, seed):
    rng = random.Random(seed)
    original = gen.draw_member
    if offset is not None:
        gen.draw_member = lambda page, member, labels: draw_member(
            page, member, labels, offset, rng
        )
    try:
        pages = [gen.design_sheet(level) for level in gen.LEVEL_TOS]
    finally:
        gen.draw_member = original
    return pages


def score(pages, path):
    gen.write_pdf(path, pages, "pilot")
    result = parse_drawing_pdf(DrawingFile(DrawingRole.DESIGN, path.name, path.read_bytes()))
    read = {(m.level, m.location): m.size for m in result.records}
    counts = {"correct": 0, "wrong": 0, "not read": 0}
    for level in gen.LEVEL_TOS:
        for member in gen.design_members(level):
            size = read.get((level, member.location))
            if size is None:
                counts["not read"] += 1
            elif size.upper() == member.size.upper():
                counts["correct"] += 1
            else:
                counts["wrong"] += 1
    return counts


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp")
    seeds = range(10)
    print(f"{'placement':32} correct   wrong  not read   (129 members x {len(seeds)} seeds)")
    for name, offset in PLACEMENTS.items():
        total = {"correct": 0, "wrong": 0, "not read": 0}
        for seed in seeds if offset is not None else [0]:
            for key, value in score(sheets(offset, seed), out / "pilot.pdf").items():
                total[key] += value
        n = sum(total.values())
        print(
            f"{name:32} {100 * total['correct'] / n:6.1f}% {100 * total['wrong'] / n:6.1f}% "
            f"{100 * total['not read'] / n:8.1f}%"
        )


if __name__ == "__main__":
    main()
