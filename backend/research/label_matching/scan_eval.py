#!/usr/bin/env python3
"""Benchmark the matchers on the 37 scanned SDD4 steel plans.

Inputs per drawing (data/sdd4_scan_test/<number>/):
  ocr_vision.json  Apple Vision words with boxes (ocr_vision.py)
  beams.csv        human beam boxes, numbered B1, B2, ... (prep_sdd4_marking.py)
  answers.csv      label-to-beam answers. SILVER: written by another Claude session, not yet
                   checked by a person. Results are provisional until the user's hand check.

Building a sheet in the shared format:
- Labels are every OCR word. A word that reads as a beam mark (`OSB0`, `OSCG1A`, `OLB11`) after a
  small OCR fix (`0` read for a leading `O`, `O` read for a digit) is a member label. The matchers
  only treat steel sizes as member labels, so a mark's text is handed to them as a placeholder
  size; its box is unchanged. All other words stay as they are, and every matcher ignores them.
- Beams are the centre lines of the human boxes: horizontal when the box is wider than tall,
  vertical otherwise. ASSUMPTION: members are horizontal or vertical. Slanted members (#437) get a
  wrong centre line.
- No thin lines: the scans have no vector linework, so the model's leader-line clues are empty.
- ASSUMPTION: pixels become points at 200 dpi (0.36 pt per pixel), the setting used for OCR.
  Rules 3 and 4 and the model scale distances by text height; Rule 1's 20-point limit does not.

Linking the answers to OCR words: each answer row that names a beam is linked to the closest
unused member label with the same text within 80 px of that beam. Rows with no such word are
"lost by OCR". Member labels left unlinked (misreads, labels the marker left out or marked `none`)
are put in `_unclear` and not scored.

Two numbers per method:
- Matching accuracy: correct share of the labels OCR found and linked (the matcher's own skill).
- End to end: correct share of every answer row that names a beam (OCR losses count as misses).

Run from backend/:  python research/label_matching/scan_eval.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from experiment import score, summarize  # noqa: E402

from app.matching.model import LabelModel  # noqa: E402
from app.matching.rules import RULES  # noqa: E402
from app.matching.sheet import Beam, Label, Sheet, save  # noqa: E402

DATA = HERE / "data" / "sdd4_scan_test"
OUT = HERE / "results"
PT = 72 / 200
PLACEHOLDER = "W12X26"
LINK_GAP_PX = 80
MARK = re.compile(r"^([A-Z0]{1,4})([BG])([0-9O]+)([A-Z]?)$")
PROJECTS = {
    "A: roof and office floors (#238-255, #341-347)": lambda n: 238 <= n <= 255 or 341 <= n <= 347,
    "B: #435": lambda n: n == 435,
    "C: tower floors (#436-449)": lambda n: 436 <= n <= 449,
}


def as_mark(text: str) -> str | None:
    """The beam mark a word reads as, with common OCR slips fixed, or None."""
    m = MARK.match(re.sub(r"[^A-Z0-9]", "", text.upper()))
    if not m:
        return None
    prefix, kind, digits, suffix = m.groups()
    prefix = prefix.replace("0", "O")
    if not prefix.strip("O") and prefix != "O":  # e.g. "OO": not a mark
        return None
    return f"{prefix}{kind}{digits.replace('O', '0')}{suffix}"


def box_gap(box, beam_box) -> float:
    x0, y0, x1, y1 = box
    bx, by, bw, bh = beam_box
    dx = max(bx - x1, x0 - (bx + bw), 0)
    dy = max(by - y1, y0 - (by + bh), 0)
    return (dx * dx + dy * dy) ** 0.5


def build(number: str):
    folder = DATA / number
    with open(folder / "beams.csv") as f:
        boxes = {r["beam"]: [float(r[k]) for k in "xywh"] for r in csv.DictReader(f)}
    with open(folder / "answers.csv") as f:
        rows = [r for r in csv.DictReader(f) if r["beam"] != "none"]
    words = json.loads((folder / "ocr_vision.json").read_text())

    labels, marks = [], {}
    for i, w in enumerate(words, 1):
        box = (w["x0"], w["y0"], w["x1"], w["y1"])
        height = (w["x1"] - w["x0"]) if w["angle"] == 90 else (w["y1"] - w["y0"])
        mark = as_mark(w["text"])
        label = Label(
            id=f"L{i}",
            text=PLACEHOLDER if mark else w["text"],
            bbox=tuple(v * PT for v in box),
            size=max(height * PT, 1.0),
            angle=float(w["angle"]),
        )
        labels.append(label)
        if mark:
            marks[label.id] = (mark, box)

    beams = []
    for bid, (x, y, w, h) in boxes.items():
        if w >= h:
            beams.append(Beam(bid, x * PT, (y + h / 2) * PT, (x + w) * PT, (y + h / 2) * PT))
        else:
            beams.append(Beam(bid, (x + w / 2) * PT, y * PT, (x + w / 2) * PT, (y + h) * PT))

    answers: dict = {}
    lost = 0
    for row in rows:
        options = [
            (box_gap(box, boxes[row["beam"]]), lid)
            for lid, (mark, box) in marks.items()
            if mark == row["label_text"] and lid not in answers
        ]
        options = [o for o in options if o[0] <= LINK_GAP_PX]
        if options:
            answers[min(options)[1]] = row["beam"]
        else:
            lost += 1
    answers["_unclear"] = [lid for lid in marks if lid not in answers]
    sheet = Sheet(
        sheet_id=f"sdd4_{number}",
        labels=labels,
        beams=beams,
        meta={"style": "real_scan", "source": "SDD4 (CC BY 4.0)", "drawing": number},
    )
    return sheet, answers, {"rows": len(rows), "lost_by_ocr": lost, "marks": len(marks)}


def main():
    numbers = sorted(p.name for p in DATA.iterdir() if p.name.isdigit())
    items = []
    for n in numbers:
        sheet, answers, info = build(n)
        save(sheet, answers, DATA / "sheets", DATA / "answers")
        items.append((n, sheet, answers, info))
    rows_total = sum(i[3]["rows"] for i in items)
    lost_total = sum(i[3]["lost_by_ocr"] for i in items)

    methods = dict(RULES)
    for tag in ("v1", "v2_posthoc"):
        model = LabelModel.load(HERE / "models" / f"label_model_{tag}.pkl")
        methods[f"Trained model {tag}"] = lambda s, m=model: m.match(s)[0]

    results = {
        "answers": "silver (another Claude session); not yet checked by a person",
        "drawings": len(items),
        "answer_rows_with_beam": rows_total,
        "lost_by_ocr": lost_total,
        "methods": {},
    }
    for name, method in methods.items():
        per_sheet = {n: score(sheet, answers, method(sheet)) for n, sheet, answers, _ in items}
        overall = summarize(list(per_sheet.values()))
        by_project = {}
        for project, test in PROJECTS.items():
            chosen = [c for n, c in per_sheet.items() if test(int(n))]
            by_project[project] = summarize(chosen)["correct"]
        correct = sum(c["correct"] for c in per_sheet.values())
        results["methods"][name] = {
            "matching": overall,
            "end_to_end": correct / rows_total,
            "by_project": by_project,
            "per_drawing": per_sheet,
        }
        print(
            f"{name}: {100 * overall['correct']:.1f}% matching, "
            f"{100 * correct / rows_total:.1f}% end to end",
            flush=True,
        )

    (OUT / "scans.json").write_text(json.dumps(results, indent=1))
    linked = rows_total - lost_total
    lines = [
        "# Scanned steel plans (SDD4, 37 drawings)",
        "",
        "**Provisional.** The answers were written by another Claude session and have not been "
        "checked by a person.",
        "",
        f"OCR (Apple Vision) found and linked {linked} of {rows_total} labels that name a beam "
        f"({100 * linked / rows_total:.1f}%); {lost_total} were lost before matching.",
        "",
        "| Method | Matching accuracy (95% range) | Wrong | No match | End to end | "
        + " | ".join(PROJECTS)
        + " |",
        "| --- | --- | --- | --- | --- | " + " | ".join("---" for _ in PROJECTS) + " |",
    ]
    for name, r in results["methods"].items():
        m = r["matching"]
        lines.append(
            f"| {name} | {100 * m['correct']:.1f}% "
            f"({100 * m['ci95'][0]:.1f}-{100 * m['ci95'][1]:.1f}) | {100 * m['wrong']:.1f}% | "
            f"{100 * m['unmatched']:.1f}% | {100 * r['end_to_end']:.1f}% | "
            + " | ".join(f"{100 * v:.1f}%" for v in r["by_project"].values())
            + " |"
        )
    lines += [
        "",
        "Matching accuracy counts only labels OCR found. End to end counts every answer row that "
        "names a beam, so OCR losses count as misses. The 95% range resamples whole drawings; "
        "drawings from one project are alike, so it is too narrow.",
    ]
    (OUT / "scans.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
