#!/usr/bin/env python3
"""Plan option 4C: hide each style family in turn.

For each of the eight families, train on the other seven and test on the hidden one. Compare
with the same model trained on all eight (the family seen). The gap between the two is how much
accuracy a style change costs the model, family by family, not just for one chosen split.

Training sheets for S6-S8 (which the main experiment never trains on) are generated here with
their own seeds. Test sheets are the main experiment's. One seed per model; settings are chosen
on validation sheets that exclude the hidden family.

Run from backend/:  python research/label_matching/lofo.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from experiment import (  # noqa: E402
    build_rows,
    choose_settings,
    evaluate_model,
    fit,
    load_split,
    summarize,
)
from generate import STYLE_NAMES, Builder  # noqa: E402

from app.matching.model import LabelModel  # noqa: E402
from app.matching.rules import RULES  # noqa: E402
from app.matching.sheet import save  # noqa: E402

DATA = HERE / "data" / "synthetic"
EXTRA = HERE / "data" / "synthetic_lofo"
FAMILIES = list(STYLE_NAMES)
HIDDEN = ["S6", "S7", "S8"]
EXTRA_SPLITS = {"train": (240, 5_000_000), "val": (40, 6_000_000)}


def make_extra() -> None:
    """Training and validation sheets for the families the main experiment holds out."""
    for split, (count, base) in EXTRA_SPLITS.items():
        if (EXTRA / split / "sheets").exists():
            continue
        for s, style in enumerate(HIDDEN):
            for i in range(count):
                sheet, answers = Builder(style, base + s * 10_000 + i).build(
                    f"{split}x_{style}_{i:04d}"
                )
                save(sheet, answers, EXTRA / split / "sheets", EXTRA / split / "answers")


def by_family(items, rows):
    out = {f: ([], []) for f in FAMILIES}
    for item, row in zip(items, rows, strict=True):
        style = item[0].meta["style"]
        out[style][0].append(item)
        out[style][1].append(row)
    return out


def main():
    started = time.time()
    make_extra()
    split_items = {
        "train": load_split("train") + load_split("train", EXTRA),
        "val": load_split("val") + load_split("val", EXTRA),
        "test": load_split("test_seen") + load_split("test_unseen"),
    }
    groups = {}
    for name, items in split_items.items():
        groups[name] = by_family(items, build_rows(items, 8))
    print(f"rows built at {time.time() - started:.0f}s", flush=True)

    def pool(split, families):
        items, rows = [], []
        for f in families:
            items += groups[split][f][0]
            rows += groups[split][f][1]
        return items, rows

    results = {}
    for condition in ["all"] + FAMILIES:
        train_families = [f for f in FAMILIES if f != condition]
        _, train_rows = pool("train", train_families)
        val_items, val_rows = pool("val", train_families)
        depth, threshold, _ = choose_settings(train_rows, val_items, val_rows, [])
        model = LabelModel(fit(train_rows, depth, 0, []), [], threshold)
        tested = FAMILIES if condition == "all" else [condition]
        for f in tested:
            items, rows = groups["test"][f]
            key = "seen" if condition == "all" else "hidden"
            results.setdefault(f, {})[key] = summarize(evaluate_model(model, items, rows))
        print(f"{condition}: depth {depth}, done at {time.time() - started:.0f}s", flush=True)

    for f in FAMILIES:
        items, _ = groups["test"][f]
        from experiment import score

        results[f]["Rule 4"] = summarize(
            [score(s, a, RULES["Rule 4: sheet pattern"](s)) for s, a in items]
        )

    (HERE / "results" / "lofo.json").write_text(json.dumps(results, indent=1))
    lines = [
        "# Hide each style family in turn",
        "",
        "Model trained on all eight families (seen) vs trained on the other seven (hidden), "
        "tested on the same 40-100 test sheets of each family. Rule 4 for reference. One seed.",
        "",
        "| Family | Model, family seen | Model, family hidden | Cost of hiding | Rule 4 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for f in FAMILIES:
        seen, hidden, rule = (results[f][k]["correct"] for k in ("seen", "hidden", "Rule 4"))
        lines.append(
            f"| {f} {STYLE_NAMES[f]} | {100 * seen:.1f}% | {100 * hidden:.1f}% "
            f"| {100 * (hidden - seen):+.1f} | {100 * rule:.1f}% |"
        )
    (HERE / "results" / "lofo.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
