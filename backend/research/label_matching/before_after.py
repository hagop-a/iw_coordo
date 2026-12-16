#!/usr/bin/env python3
"""Phase 4: does better label matching change which planted mistakes Coordo catches?

Part A runs the KIPP v4 seeded set (13 planted mistakes, outside the repository) with each label
matcher. Part B redraws the repository's sample steel set (7 planted mistakes, answer key in
eval/expected_conflicts.json) with its labels moved into hidden styles, on both the design plans
(size labels) and the shop plans (piece marks), and runs the full checkers with each matcher.

Run from backend/:  python research/label_matching/before_after.py [--v4 DIR]
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND.parent / "sample_data"))
sys.path.insert(0, str(BACKEND / "eval"))

import drawings as gen  # noqa: E402
import run_eval  # noqa: E402

from app.checkers.registry import run_checkers  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.domain.enums import DrawingRole  # noqa: E402
from app.parsers.bundle import build_snapshot  # noqa: E402
from app.parsers.drawings import DrawingFile, parse_drawing_pdf  # noqa: E402

MATCHERS = ["rule", "model"]
SEEDS = [0, 1, 2]
TEXT = 8.0


# ---------------------------------------------------------------------------------------------
# Part A: KIPP v4 as drawn


def part_a(v4: Path) -> dict:
    design = v4 / "design_drawings" / "KIPP-HS_Design_Set_Current.pdf"
    seeded = v4 / "test_variants" / "seeded_conflicts" / "SD-003_051200-01_R1_SEEDED.pdf"
    key = v4 / "test_variants" / "seeded_conflicts" / "conflicts_answer_key.csv"
    clean = v4 / "shop_drawings" / "SD-003_051200-01_R1.pdf"
    out = {}
    for matcher in MATCHERS:
        started = time.time()
        run = subprocess.run(
            [
                sys.executable,
                str(BACKEND / "eval" / "run_drawing_eval.py"),
                "--design",
                str(design),
                "--shop",
                str(seeded),
                "--answer-key",
                str(key),
                "--clean-shop",
                str(clean),
            ],
            capture_output=True,
            text=True,
            cwd=BACKEND,
            env={**_env(), "LABEL_MATCHER": matcher},
        )
        text = run.stdout + run.stderr
        found = re.search(r"Found \((\d+)\)", text)
        missed = re.search(r"Missed \((\d+)\)", text)
        false = re.search(r"False positives \((\d+)\)", text)
        clean_count = re.search(r"Clean set: (\d+) conflicts", text)
        review, sheets, seconds = 0, 0, 0.0
        for path, role in ((design, DrawingRole.DESIGN), (seeded, DrawingRole.SHOP)):
            t = time.time()
            result = parse_drawing_pdf(DrawingFile(role, path.name, path.read_bytes()), matcher)
            seconds += time.time() - t
            sheets += len(result.sheets)
            review += sum("needs review" in w.message for w in result.warnings)
        out[matcher] = {
            "caught": int(found.group(1)) if found else None,
            "missed": int(missed.group(1)) if missed else None,
            "false_alarms": int(false.group(1)) if false else None,
            "clean_set_conflicts": int(clean_count.group(1)) if clean_count else None,
            "labels_sent_to_review": review,
            "seconds_per_sheet": seconds / max(sheets, 1),
            "wall_seconds": time.time() - started,
        }
        if found is None:
            out[matcher]["output_tail"] = text[-800:]
    return out


def _env():
    import os

    return dict(os.environ)


# ---------------------------------------------------------------------------------------------
# Part B: the sample set redrawn in hidden styles


def draw_member(page, member, labels, style: str, rng: random.Random) -> None:
    x1, y1 = gen.to_page(member.x1, member.y1)
    x2, y2 = gen.to_page(member.x2, member.y2)
    page.line(x1, y1, x2, y2, width=2.5 if member.kind == "G" else 1.5)
    horizontal = member.y1 == member.y2
    for index, label in enumerate(labels):
        width = gen.text_width(label, TEXT)
        stack = 10 * (len(labels) - 1 - index) if horizontal else -10 * index
        # Along the member: the generator's own spot, or a random one, clear of midspan.
        t = rng.choice([rng.uniform(0.12, 0.38), rng.uniform(0.62, 0.88)])
        leader = style == "S8" and rng.random() < 0.6
        if style == "sample":
            if horizontal:
                quarter_x = x1 + (x2 - x1) / 4
                page.centered(quarter_x, y1 + 6 + stack, label)
            else:
                page.text(x1 + 6, (y1 + y2) / 2 - 3 + stack, label)
            continue
        gap = 3.5 * TEXT if style == "S6" else 4.0
        if leader:
            gap += rng.uniform(2.0, 5.0) * TEXT
        if horizontal:
            cx = x1 + (x2 - x1) * t
            base = y1 + gap + 2 + stack
            page.text(cx - width / 2, base, label)
            if leader:
                page.line(cx, base - 1, cx + rng.uniform(-10, 10), y1 + 1, width=0.4)
        else:
            cy = y1 + (y2 - y1) * t
            page.text(x1 + gap, cy - 3 + stack, label)
            if leader:
                page.line(x1 + gap - 1, cy, x1 + 1, cy + rng.uniform(-10, 10), width=0.4)


def redraw(style: str, seed: int, out: Path) -> Path:
    rng = random.Random(seed)
    original = gen.draw_member
    gen.draw_member = lambda page, member, labels: draw_member(page, member, labels, style, rng)
    try:
        documents = out / "documents"
        documents.mkdir(parents=True, exist_ok=True)
        gen.write_pdf(
            documents / "structural_framing_plans_S-104_to_S-106.pdf",
            [gen.design_sheet(level) for level in gen.LEVEL_TOS],
            "design",
        )
        gen.write_pdf(
            documents / "S-03_steel_shop_drawings_L4-L6.pdf",
            [gen.shop_sheet(level) for level in gen.LEVEL_TOS],
            "shop",
        )
    finally:
        gen.draw_member = original
    return documents


def score_sample(documents: Path, matcher: str) -> dict:
    get_settings().label_matcher = matcher
    spec = json.loads((BACKEND / "eval" / "expected_conflicts.json").read_text())
    drawings = run_eval.load_drawings(documents)
    t = time.time()
    bundle = build_snapshot(run_eval.load_files("csv"), drawings)
    seconds = time.time() - t
    from datetime import date

    bundle.snapshot.data_date = date.fromisoformat(spec["data_date"])
    result = run_checkers(bundle.snapshot)
    stl = [c for c in spec["conflicts"] if c["rule_id"].startswith("STL")]
    report = run_eval.compare(result, stl, "csv")
    stl_missed = [item["id"] for item in report.missed]
    stl_false = [
        f"{c.rule_id} {sorted(c.affected_item_ids)}"
        for c in report.false_positives
        if c.rule_id.startswith("STL")
    ]
    wrong_values = report.value_mismatches
    review = sum("needs review" in w.message for w in bundle.warnings)
    expected = stl
    return {
        "caught": len(expected) - len(stl_missed),
        "of": len(expected),
        "false_alarms": len(stl_false),
        "labels_sent_to_review": review,
        "seconds": seconds,
        "missed": stl_missed,
        "false_alarm_details": stl_false,
        "value_mismatches": wrong_values,
    }


def part_b() -> dict:
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for style in ["sample", "S6", "S8"]:
            for seed in SEEDS if style != "sample" else [0]:
                documents = redraw(style, seed, Path(tmp) / f"{style}_{seed}")
                for matcher in MATCHERS:
                    out.setdefault(style, {}).setdefault(matcher, []).append(
                        score_sample(documents, matcher)
                    )
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--v4", type=Path, default=Path.home() / "Downloads" / "kipp_hs_dataset_v4")
    args = parser.parse_args()
    results = {
        "part_a_v4": part_a(args.v4) if args.v4.exists() else "v4 set not found",
        "part_b_sample_redrawn": part_b(),
    }
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "before_after.json").write_text(json.dumps(results, indent=1))
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
