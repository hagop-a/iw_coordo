#!/usr/bin/env python3
"""Score the four rules and the frozen model on the hand-marked real sheets.

The model was frozen (models/label_model_v1.pkl) before any real sheet was marked, and is not
changed after. NIST is reported separately as well as pooled, as the plan asks.

Run from backend/:  python research/label_matching/real_eval.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from experiment import score, summarize  # noqa: E402
from viz import draw  # noqa: E402

from app.matching.model import LabelModel  # noqa: E402
from app.matching.rules import RULES  # noqa: E402
from app.matching.sheet import load_answers, load_sheet  # noqa: E402

DATA = HERE / "data" / "real"
SHEET_NAMES = {
    "real_nist_office_p30": "NIST office p.30",
    "real_new_smith_p17": "New Smith MS p.17",
    "real_osu_medical_p10": "OSU medical p.10",
    "real_woodbridge_hs_p40": "Woodbridge HS p.40",
    "real_loudoun_es_p8": "Loudoun ES p.8 (Area D excerpt)",
}


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="v1", help="v1 is the frozen model")
    args = parser.parse_args()
    model = LabelModel.load(HERE / "models" / f"label_model_{args.model}.pkl")
    out_name = "real" if args.model == "v1" else f"real_{args.model}"
    items = [
        (load_sheet(p), load_answers(DATA / "answers" / p.name))
        for p in sorted((DATA / "sheets").glob("*.json"))
    ]
    methods = {**RULES, "Trained model": lambda s: model.match(s)[0]}
    results = {}
    figures = HERE / "results" / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    for name, method in methods.items():
        per_sheet = []
        for sheet, answers in items:
            matches = method(sheet)
            counts = score(sheet, answers, matches)
            per_sheet.append(counts)
            results.setdefault(name, {})[sheet.sheet_id] = counts
            if args.model == "v1" and name in (
                "Rule 1: nearest beam, 20-point limit",
                "Trained model",
            ):
                tag = "rule1" if name.startswith("Rule 1") else "model"
                draw(
                    sheet,
                    figures / f"{sheet.sheet_id}_{tag}.png",
                    answers,
                    matches,
                    title=f"{sheet.sheet_id}: {name}",
                )
        results[name]["pooled"] = summarize(per_sheet)
    # How many accepted model matches fall below the Coordo review cutoff.
    review = {}
    for sheet, answers in items:
        matches, confidence = model.match(sheet)
        low = [k for k, v in confidence.items() if v < model.confidence_cutoff]
        review[sheet.sheet_id] = {
            "below_cutoff": len(low),
            "below_cutoff_wrong": sum(matches[k] != answers.get(k) for k in low),
            "above_cutoff_wrong": sum(
                matches[k] != answers.get(k) for k in confidence if k not in low and answers.get(k)
            ),
        }
    results["review_at_cutoff"] = review
    (HERE / "results" / f"{out_name}.json").write_text(json.dumps(results, indent=1))
    lines = [
        "# Real sheets",
        "",
        "Size labels matched to the right beam (correct / wrong / unmatched).",
        "",
        "| Method | " + " | ".join(SHEET_NAMES[s.sheet_id] for s, _ in items) + " | Pooled |",
        "| --- |" + " --- |" * (len(items) + 1),
    ]
    for name in methods:
        row = results[name]
        cells = []
        for sheet, _ in items:
            c = row[sheet.sheet_id]
            n = c["correct"] + c["wrong"] + c["unmatched"]
            cells.append(
                f"{c['correct']}/{n} ({100 * c['correct'] / n:.1f}%), "
                f"{c['wrong']} wrong, {c['unmatched']} unmatched"
            )
        pooled = row["pooled"]
        cells.append(
            f"{100 * pooled['correct']:.1f}% ({100 * pooled['ci95'][0]:.0f}-"
            f"{100 * pooled['ci95'][1]:.0f}%)"
        )
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += ["", f"Model confidence cutoff {model.confidence_cutoff:.3f}: " + json.dumps(review)]
    (HERE / "results" / f"{out_name}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
