#!/usr/bin/env python3
"""Draw a sheet in the shared format, optionally coloring matches right (green) or wrong (red).

Run from backend/:  python research/label_matching/viz.py SHEET.json OUT.png [--answers A.json]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from app.matching.sheet import Sheet, is_size_text, load_sheet  # noqa: E402


def draw(sheet: Sheet, out: Path, answers=None, matches=None, title=None, clip=None) -> None:
    xs = [v for b in sheet.beams for v in (b.x1, b.x2)] + [lab.bbox[2] for lab in sheet.labels]
    ys = [v for b in sheet.beams for v in (b.y1, b.y2)] + [lab.bbox[3] for lab in sheet.labels]
    x0, y0, x1, y1 = clip or (min(xs) - 20, min(ys) - 20, max(xs) + 20, max(ys) + 20)
    width = 14
    fig, ax = plt.subplots(figsize=(width, width * (y1 - y0) / max(x1 - x0, 1)))
    for line in sheet.lines:
        ax.plot([line.x1, line.x2], [line.y1, line.y2], color="0.6", lw=0.4)
    beams = {b.id: b for b in sheet.beams}
    for b in sheet.beams:
        ax.plot([b.x1, b.x2], [b.y1, b.y2], color="black", lw=1.6)
    for label in sheet.labels:
        color = "0.35"
        if answers is not None and matches is not None and is_size_text(label.text):
            color = "green" if matches.get(label.id) == answers.get(label.id) else "red"
            guess = beams.get(matches.get(label.id) or "")
            if guess is not None and color == "red":
                cx, cy = label.center
                mx, my = (guess.x1 + guess.x2) / 2, (guess.y1 + guess.y2) / 2
                ax.annotate(
                    "",
                    (mx, my),
                    (cx, cy),
                    arrowprops={"arrowstyle": "->", "color": "red", "lw": 0.8},
                )
        b = label.bbox
        ax.add_patch(
            plt.Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=False, ec=color, lw=0.4)
        )
        ax.text(
            *label.center,
            label.text,
            rotation=label.angle,
            ha="center",
            va="center",
            fontsize=max(label.size * 0.55 * 14 / ((x1 - x0) / 100), 2),
            color=color,
        )
    ax.set_xlim(x0, x1)
    ax.set_ylim(y1, y0)
    ax.set_aspect("equal")
    ax.axis("off")
    if title:
        ax.set_title(title)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sheet", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    sheet = load_sheet(args.sheet)
    draw(sheet, args.out, title=f"{sheet.sheet_id} ({sheet.meta.get('style')})")


if __name__ == "__main__":
    main()
