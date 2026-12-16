#!/usr/bin/env python3
"""Train the label model and score it against the four rules on generated sheets.

Settings are chosen on the validation split only. The hidden styles (S6-S8) are never used to
choose anything. Results go to results/synthetic.json and results/synthetic.md; the frozen model
goes to models/.

Run from backend/:  python research/label_matching/experiment.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from app.matching.model import (  # noqa: E402
    FEATURES,
    LEADER,
    PATTERN,
    LabelModel,
    PairRows,
    drop,
    sheet_rows,
)
from app.matching.rules import RULES  # noqa: E402
from app.matching.sheet import Sheet, is_size_text, load_answers, load_sheet  # noqa: E402

DATA = HERE / "data" / "synthetic"
RESULTS = HERE / "results"
MODELS = HERE / "models"
SEEDS = [0, 1, 2]
DEPTHS = [4, 6, 8]
THRESHOLDS = [0.02, 0.05, 0.1, 0.2, 0.3, 0.5]


# ---------------------------------------------------------------------------------------------
# Loading and scoring


def load_split(split: str, root: Path = DATA) -> list[tuple[Sheet, dict]]:
    sheets = sorted((root / split / "sheets").glob("*.json"))
    return [(load_sheet(p), load_answers(root / split / "answers" / p.name)) for p in sheets]


def score(sheet: Sheet, answers: dict, matches: dict) -> dict:
    """Counts over size labels that belong to a beam, plus labels matched that belong to none."""
    counts = {"correct": 0, "wrong": 0, "unmatched": 0, "false_match": 0}
    unclear = set(answers.get("_unclear", []))  # hand-marked as undecidable: left out
    for label in sheet.labels:
        if label.id in unclear:
            continue
        truth = answers.get(label.id)
        guess = matches.get(label.id)
        if truth is None:
            counts["false_match"] += guess is not None
            continue
        if not is_size_text(label.text):
            continue
        if guess is None:
            counts["unmatched"] += 1
        elif guess == truth:
            counts["correct"] += 1
        else:
            counts["wrong"] += 1
    return counts


def summarize(per_sheet: list[dict], rng_seed: int = 0, draws: int = 1000) -> dict:
    """Accuracy over all size labels, with a 95% range from resampling whole sheets."""
    totals = defaultdict(int)
    for counts in per_sheet:
        for key, value in counts.items():
            totals[key] += value
    n = totals["correct"] + totals["wrong"] + totals["unmatched"]
    rng = np.random.default_rng(rng_seed)
    correct = np.array([c.get("correct", 0) for c in per_sheet])
    sizes = np.array(
        [c.get("correct", 0) + c.get("wrong", 0) + c.get("unmatched", 0) for c in per_sheet]
    )
    samples = []
    for _ in range(draws):
        pick = rng.integers(0, len(per_sheet), len(per_sheet))
        samples.append(correct[pick].sum() / max(sizes[pick].sum(), 1))
    low, high = np.percentile(samples, [2.5, 97.5])
    return {
        "labels": n,
        "sheets": len(per_sheet),
        "correct": totals["correct"] / max(n, 1),
        "wrong": totals["wrong"] / max(n, 1),
        "unmatched": totals["unmatched"] / max(n, 1),
        "false_matches": totals["false_match"],
        "ci95": [float(low), float(high)],
    }


def _rows_job(item):
    sheet, answers = item
    return sheet_rows(sheet, answers)


def build_rows(items, workers: int) -> list[PairRows]:
    with Pool(workers) as pool:
        return pool.map(_rows_job, items, chunksize=8)


def _rules_job(item):
    sheet, answers = item
    return {name: score(sheet, answers, rule(sheet)) for name, rule in RULES.items()}


def candidate_recall(items, rows: list[PairRows]) -> float:
    """How often the right beam is among a label's candidates."""
    hit = total = 0
    for (sheet, answers), r in zip(items, rows, strict=True):
        candidates = defaultdict(set)
        for label_id, beam_id in r.pairs:
            candidates[label_id].add(beam_id)
        for label in sheet.labels:
            truth = answers.get(label.id)
            if truth is None or not is_size_text(label.text):
                continue
            total += 1
            hit += truth in candidates[label.id]
    return hit / max(total, 1)


# ---------------------------------------------------------------------------------------------
# Model


def fit(rows: list[PairRows], depth: int, seed: int, removed: list[str]):
    x = np.vstack([r.x for r in rows if r.rows])
    y = np.concatenate([np.asarray(r.targets) for r in rows if r.rows])
    estimator = HistGradientBoostingClassifier(
        max_depth=depth,
        learning_rate=0.1,
        max_iter=300,
        max_features=0.8,  # so the three seeds train genuinely different models
        early_stopping=False,
        random_state=seed,
    )
    estimator.fit(drop(x, removed), y)
    return estimator


def evaluate_model(model: LabelModel, items, rows) -> list[dict]:
    out = []
    for (sheet, answers), r in zip(items, rows, strict=True):
        matches, _ = model.match(sheet, r)
        out.append(score(sheet, answers, matches))
    return out


def accuracy(per_sheet: list[dict]) -> float:
    return summarize(per_sheet, draws=1)["correct"]


def by_style(items, per_sheet: list[dict]) -> dict:
    groups = defaultdict(list)
    for (sheet, _), counts in zip(items, per_sheet, strict=True):
        groups[sheet.meta["style"]].append(counts)
    return {style: summarize(groups[style]) for style in sorted(groups)}


def choose_settings(train_rows, val_items, val_rows, removed) -> tuple[int, float, dict]:
    log = {}
    best = (-1.0, None, None)
    for depth in DEPTHS:
        estimator = fit(train_rows, depth, SEEDS[0], removed)
        for threshold in THRESHOLDS:
            model = LabelModel(estimator, removed, threshold)
            value = accuracy(evaluate_model(model, val_items, val_rows))
            log[f"depth={depth},threshold={threshold}"] = value
            if value > best[0]:
                best = (value, depth, threshold)
    return best[1], best[2], log


def confidence_cutoff(model: LabelModel, val_items, val_rows, target: float = 0.99) -> float:
    """The lowest score at which at least `target` of the matches accepted are right."""
    scored = []
    for (sheet, answers), r in zip(val_items, val_rows, strict=True):
        matches, confidence = model.match(sheet, r)
        for label in sheet.labels:
            beam = matches.get(label.id)
            if beam is None or not is_size_text(label.text):
                continue
            scored.append((confidence[label.id], beam == answers.get(label.id)))
    scored.sort(reverse=True)
    best = 1.0
    right = 0
    for i, (value, ok) in enumerate(scored, start=1):
        right += ok
        if right / i >= target:
            best = value
    return best


def model_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# ---------------------------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--skip-ablation", action="store_true")
    parser.add_argument("--tag", default="v1", help="model and results name; v1 is frozen")
    args = parser.parse_args()
    random.seed(0)
    started = time.time()

    splits = {
        name: load_split(name, args.data) for name in ("train", "val", "test_seen", "test_unseen")
    }
    rows = {name: build_rows(items, args.workers) for name, items in splits.items()}
    pair_count = sum(len(r.rows) for r in rows["train"])
    print(f"rows built in {time.time() - started:.0f}s; {pair_count} training pairs")
    recall = {name: candidate_recall(splits[name], rows[name]) for name in splits}
    print("candidate recall:", {k: round(v, 4) for k, v in recall.items()})

    results: dict = {
        "features": FEATURES,
        "training_pairs": pair_count,
        "candidate_recall": recall,
        "methods": {},
    }

    # Rules
    for split in ("val", "test_seen", "test_unseen"):
        with Pool(args.workers) as pool:
            per_sheet = pool.map(_rules_job, splits[split], chunksize=8)
        for name in RULES:
            entry = results["methods"].setdefault(name, {})
            scores = [s[name] for s in per_sheet]
            entry[split] = summarize(scores)
            entry[f"{split}_by_style"] = by_style(splits[split], scores)
    print(f"rules scored at {time.time() - started:.0f}s")

    # Model: settings from validation, then three seeds.
    variants = {"Trained model": []}
    if not args.skip_ablation:
        variants["Trained model without sheet-pattern clues"] = PATTERN
        variants["Trained model without leader-line clues"] = LEADER
    for name, removed in variants.items():
        depth, threshold, log = choose_settings(rows["train"], splits["val"], rows["val"], removed)
        print(f"{name}: depth {depth}, no-match threshold {threshold}")
        entry = results["methods"].setdefault(name, {})
        entry["settings"] = {"max_depth": depth, "no_match_threshold": threshold, "grid": log}
        per_seed = defaultdict(list)
        for seed in SEEDS:
            model = LabelModel(fit(rows["train"], depth, seed, removed), removed, threshold)
            for split in ("val", "test_seen", "test_unseen"):
                per_seed[split].append(evaluate_model(model, splits[split], rows[split]))
            if seed == SEEDS[0] and not removed:
                model.confidence_cutoff = confidence_cutoff(model, splits["val"], rows["val"])
                model.info = {"max_depth": depth, "seed": seed, "trained_on": "S1-S5, 1200 sheets"}
                path = MODELS / f"label_model_{args.tag}.pkl"
                model.save(path)
                results["frozen_model"] = {
                    "path": str(path.relative_to(HERE)),
                    "sha256_12": model_hash(path),
                    "confidence_cutoff": model.confidence_cutoff,
                }
        for split, runs in per_seed.items():
            summaries = [summarize(run) for run in runs]
            # Report the mean over seeds; the 95% range is the widest of the three.
            entry[split] = {
                **summaries[0],
                "correct": float(np.mean([s["correct"] for s in summaries])),
                "wrong": float(np.mean([s["wrong"] for s in summaries])),
                "unmatched": float(np.mean([s["unmatched"] for s in summaries])),
                "seed_correct": [s["correct"] for s in summaries],
                "ci95": [
                    min(s["ci95"][0] for s in summaries),
                    max(s["ci95"][1] for s in summaries),
                ],
            }
            styles = [by_style(splits[split], run) for run in runs]
            entry[f"{split}_by_style"] = {
                style: {
                    **styles[0][style],
                    "correct": float(np.mean([s[style]["correct"] for s in styles])),
                    "wrong": float(np.mean([s[style]["wrong"] for s in styles])),
                    "unmatched": float(np.mean([s[style]["unmatched"] for s in styles])),
                }
                for style in styles[0]
            }
        print(f"{name} done at {time.time() - started:.0f}s")

    importance = feature_importance(rows, splits, MODELS / f"label_model_{args.tag}.pkl")
    results["feature_importance"] = importance
    RESULTS.mkdir(exist_ok=True)
    name = "synthetic" if args.tag == "v1" else f"synthetic_{args.tag}"
    (RESULTS / f"{name}.json").write_text(json.dumps(results, indent=1))
    (RESULTS / f"{name}.md").write_text(markdown(results))
    print(markdown(results))


def feature_importance(rows, splits, path: Path) -> dict:
    """Permutation importance on validation pairs: how much the pair-level log loss rises when
    one clue is shuffled. Measured on the frozen model."""
    model = LabelModel.load(path)
    x = np.vstack([r.x for r in rows["val"] if r.rows])
    y = np.concatenate([np.asarray(r.targets) for r in rows["val"] if r.rows])
    rng = np.random.default_rng(0)

    def loss(matrix):
        p = np.clip(model.estimator.predict_proba(matrix)[:, 1], 1e-6, 1 - 1e-6)
        return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))

    base = loss(x)
    out = {}
    for i, name in enumerate(FEATURES):
        shuffled = x.copy()
        shuffled[:, i] = rng.permutation(shuffled[:, i])
        out[name] = loss(shuffled) - base
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def pct(value: float) -> str:
    return f"{100 * value:.1f}%"


def markdown(results: dict) -> str:
    lines = ["# Label matching on generated sheets", ""]
    lines.append(
        "Accuracy on size labels (share matched to the right beam), with 95% ranges from "
        "resampling whole sheets. The trained model's figures are the mean of three seeds."
    )
    lines.append("")
    lines.append("| Method | Validation | Seen styles | Unseen styles |")
    lines.append("| --- | --- | --- | --- |")
    for name, entry in results["methods"].items():
        cells = []
        for split in ("val", "test_seen", "test_unseen"):
            s = entry[split]
            cells.append(f"{pct(s['correct'])} ({pct(s['ci95'][0])}-{pct(s['ci95'][1])})")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("## By style family (correct / wrong / unmatched)")
    lines.append("")
    styles = sorted(
        {
            style
            for entry in results["methods"].values()
            for split in ("test_seen_by_style", "test_unseen_by_style")
            for style in entry.get(split, {})
        }
    )
    lines.append("| Method | " + " | ".join(styles) + " |")
    lines.append("| --- |" + " --- |" * len(styles))
    for name, entry in results["methods"].items():
        merged = {**entry.get("test_seen_by_style", {}), **entry.get("test_unseen_by_style", {})}
        cells = [
            f"{pct(merged[s]['correct'])} / {pct(merged[s]['wrong'])} / "
            f"{pct(merged[s]['unmatched'])}"
            if s in merged
            else ""
            for s in styles
        ]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append(
        f"Training pairs: {results['training_pairs']}. Candidate recall (right beam among "
        f"the {8} closest): "
        + ", ".join(f"{k} {pct(v)}" for k, v in results["candidate_recall"].items())
        + "."
    )
    frozen = results.get("frozen_model")
    if frozen:
        lines.append(
            f"Frozen model: `{frozen['path']}` (sha256 {frozen['sha256_12']}), confidence "
            f"cutoff {frozen['confidence_cutoff']:.3f}."
        )
    lines.append("")
    lines.append("## Clue importance (rise in log loss when shuffled, validation pairs)")
    lines.append("")
    for name, value in results.get("feature_importance", {}).items():
        lines.append(f"- {name}: {value:.4f}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    _ = math
    main()
