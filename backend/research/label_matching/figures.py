#!/usr/bin/env python3
"""Paper figures: the matching problem, the eight style families, accuracy by family.

Real-sheet figures (right and wrong matches colored) are written by real_eval.py.
Run from backend/:  python research/label_matching/figures.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from generate import STYLE_NAMES  # noqa: E402

from app.matching.rules import rule1  # noqa: E402
from app.matching.sheet import is_size_text, load_answers, load_sheet  # noqa: E402

OUT = HERE / "results" / "figures"
DATA = HERE / "data" / "synthetic"
# Fixed categorical order (reference palette, light mode): one hue per method, never cycled.
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2"]
TEXT, MUTED = "#191919", "#666666"


def sheet_path(style: str) -> tuple[Path, Path]:
    split = "test_unseen" if style in ("S6", "S7", "S8") else "test_seen"
    path = DATA / split / "sheets" / f"{split}_{style}_0000.json"
    return path, DATA / split / "answers" / path.name


def draw_crop(ax, sheet, answers=None, matches=None, size=None, axis_points=210.0):
    """One bay-sized window of a sheet, centered on a size label near the sheet's middle."""
    labels = [label for label in sheet.labels if is_size_text(label.text)]
    size = size or 32 * sheet.meta.get("text_size", 7.0)
    xs = sorted(label.center[0] for label in labels)
    ys = sorted(label.center[1] for label in labels)
    mid = (xs[len(xs) // 2], ys[len(ys) // 2])
    center = min(
        labels, key=lambda lab: (lab.center[0] - mid[0]) ** 2 + (lab.center[1] - mid[1]) ** 2
    )
    cx, cy = center.center
    x0, y0, x1, y1 = cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2
    for line in sheet.lines:
        ax.plot([line.x1, line.x2], [line.y1, line.y2], color="#9c9c9c", lw=0.5)
    for beam in sheet.beams:
        ax.plot([beam.x1, beam.x2], [beam.y1, beam.y2], color=TEXT, lw=1.6)
    for label in sheet.labels:
        lx, ly = label.center
        if not (x0 - 40 < lx < x1 + 40 and y0 - 40 < ly < y1 + 40):
            continue
        color = MUTED
        if matches is not None and is_size_text(label.text):
            color = "#008a17" if matches.get(label.id) == answers.get(label.id) else "#ec4647"
        ax.text(
            lx,
            ly,
            label.text,
            rotation=label.angle,
            ha="center",
            va="center",
            fontsize=label.size * 0.85 * axis_points / size,
            color=color,
            clip_on=True,
        )
    ax.set_xlim(x0, x1)
    ax.set_ylim(y1, y0)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_color("#cccccc")


def fig_styles():
    fig, axes = plt.subplots(2, 4, figsize=(13, 6.8))
    for ax, style in zip(axes.flat, STYLE_NAMES, strict=True):
        path, _ = sheet_path(style)
        draw_crop(ax, load_sheet(path))
        hidden = style in ("S6", "S7", "S8")
        ax.set_title(
            f"{style} {STYLE_NAMES[style]}" + ("  (hidden)" if hidden else ""),
            fontsize=10,
            color=TEXT,
            fontweight="bold" if hidden else "normal",
        )
    fig.suptitle(
        "The eight label style families. S1-S5 train the model; S6-S8 are held out.",
        fontsize=11,
        color=TEXT,
    )
    fig.tight_layout()
    fig.savefig(OUT / "fig_styles.png", dpi=160)
    plt.close(fig)


def fig_problem():
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.6))
    for ax, style, title in (
        (axes[0], "S1", "Easy: labels centered beside their beams"),
        (axes[1], "S8", "Hard: crowded labels moved away on leader lines"),
    ):
        path, answer_path = sheet_path(style)
        sheet, answers = load_sheet(path), load_answers(answer_path)
        draw_crop(ax, sheet, answers, rule1(sheet), axis_points=330.0)
        ax.set_title(title, fontsize=10, color=TEXT)
    fig.suptitle(
        "Coordo's current rule (nearest beam within 20 pt): green right, red wrong or unmatched",
        fontsize=10,
        color=TEXT,
    )
    fig.tight_layout()
    fig.savefig(OUT / "fig_problem.png", dpi=160)
    plt.close(fig)


def fig_by_family():
    results = json.loads((HERE / "results" / "synthetic.json").read_text())
    methods = [
        "Rule 1: nearest beam, 20-point limit",
        "Rule 2: nearest beam, no limit",
        "Rule 3: optimal matching",
        "Rule 4: sheet pattern",
        "Trained model",
    ]
    styles = list(STYLE_NAMES)
    fig, ax = plt.subplots(figsize=(12, 4.6))
    width = 0.15
    for i, (name, color) in enumerate(zip(methods, COLORS, strict=True)):
        entry = results["methods"][name]
        merged = {**entry["test_seen_by_style"], **entry["test_unseen_by_style"]}
        values = [100 * merged[s]["correct"] for s in styles]
        xs = [j + (i - 2) * width for j in range(len(styles))]
        ax.bar(
            xs,
            values,
            width=width - 0.02,
            color=color,
            label=name.split(":")[0] + (": " + name.split(": ")[1] if ":" in name else ""),
        )
    ax.axvline(4.5, color="#999999", lw=0.8, ls="--")
    ax.text(4.55, 103, "hidden styles", color=MUTED, fontsize=9, va="bottom")
    ax.set_xticks(range(len(styles)))
    ax.set_xticklabels([f"{s}\n{STYLE_NAMES[s]}" for s in styles], fontsize=8, color=TEXT)
    ax.set_ylabel("Size labels matched correctly (%)", color=TEXT)
    ax.set_ylim(0, 110)
    ax.grid(axis="y", color="#eeeeee")
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.legend(fontsize=8, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.2), frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "fig_by_family.png", dpi=160)
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    fig_styles()
    fig_problem()
    fig_by_family()
    print(f"figures in {OUT}")


if __name__ == "__main__":
    main()
