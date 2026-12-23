#!/usr/bin/env python3
"""Plan option 8A: frozen DINOv2 plus a small layer. Does seeing the drawing beat measuring it?

For each label and each of its 6 closest beams, a 224 x 224 picture is drawn around the label at
the same zoom everywhere (16 text heights across): beams in black, the candidate beam in red,
other text boxes in gray and the label's box in blue. Pictures are drawn from the extracted
geometry (the shared format), so DINOv2 sees exactly what the other methods get; text appears as
boxes, not lettering. Frozen DINOv2 ViT-S/14 turns each picture into 384 numbers once; a logistic
layer scores the pairs; optimal matching turns scores into matches, as for the trained model.

Trained on 100 sheets (20 per training family), settings chosen on 20 validation sheets, tested
on the LLM benchmark sheets. The Phase 1 model is retrained on the same 100 sheets for a fair
comparison (plan step 2.8).

Run from backend/:  python research/label_matching/dino.py
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))

from experiment import fit, load_split, summarize  # noqa: E402
from llm_bench import build_test_set, totals  # noqa: E402
from llm_bench import score as score_sheet  # noqa: E402

from app.matching.model import LabelModel, sheet_rows  # noqa: E402
from app.matching.rules import _eligible, assign  # noqa: E402
from app.matching.sheet import candidates, is_member_text  # noqa: E402

SIZE = 224
ZOOM = 40.0  # picture width in text heights; shows 90% of candidate beams (16 showed 52%)
K = 6
TRAIN_PER_FAMILY = 20
VAL_PER_FAMILY = 4
LABELS_PER_SHEET = 40
OUT = HERE / "results"
CACHE = HERE / "data" / "dino"


def pairs_for(sheet, rng=None, limit=None):
    """(label, beam) candidate pairs: each member label with its K closest eligible beams."""
    labels = [label for label in sheet.labels if is_member_text(label.text)]
    if rng is not None and limit and len(labels) > limit:
        labels = rng.sample(labels, limit)
    out = []
    for label in labels:
        for beam, _ in candidates(label, _eligible(label, sheet.beams), K):
            out.append((label, beam))
    return out


def render(sheet, label, beam) -> Image.Image:
    h = max(label.size, 1.0)
    side = ZOOM * h
    cx, cy = label.center
    scale = SIZE / side
    x0, y0 = cx - side / 2, cy - side / 2

    def at(x, y):
        return ((x - x0) * scale, (y - y0) * scale)

    image = Image.new("RGB", (SIZE, SIZE), "white")
    draw = ImageDraw.Draw(image)
    for line in sheet.lines:
        draw.line([at(line.x1, line.y1), at(line.x2, line.y2)], fill=(170, 170, 170), width=1)
    for other in sheet.beams:
        draw.line([at(other.x1, other.y1), at(other.x2, other.y2)], fill=(0, 0, 0), width=2)
    for other in sheet.labels:
        bx0, by0 = at(other.bbox[0], other.bbox[1])
        bx1, by1 = at(other.bbox[2], other.bbox[3])
        if bx1 < 0 or by1 < 0 or bx0 > SIZE or by0 > SIZE:
            continue
        draw.rectangle([bx0, by0, bx1, by1], fill=(200, 200, 200))
    draw.line([at(beam.x1, beam.y1), at(beam.x2, beam.y2)], fill=(220, 0, 0), width=3)
    bx0, by0 = at(label.bbox[0], label.bbox[1])
    bx1, by1 = at(label.bbox[2], label.bbox[3])
    draw.rectangle([bx0, by0, bx1, by1], fill=(120, 160, 255), outline=(0, 0, 220), width=2)
    return image


class Embedder:
    def __init__(self):
        import torch
        from transformers import AutoModel

        self.torch = torch
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.model = AutoModel.from_pretrained("facebook/dinov2-small").to(self.device).eval()
        self.mean = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
        self.std = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)

    def __call__(self, images: list[Image.Image]) -> np.ndarray:
        torch = self.torch
        out = []
        for start in range(0, len(images), 128):
            batch = np.stack(
                [np.asarray(im, dtype=np.float32) / 255.0 for im in images[start : start + 128]]
            )
            x = (torch.from_numpy(batch).permute(0, 3, 1, 2) - self.mean) / self.std
            with torch.no_grad():
                hidden = self.model(pixel_values=x.to(self.device)).last_hidden_state
            # The class token plus the mean of the patch tokens: 384 + 384 numbers.
            features = torch.cat([hidden[:, 0], hidden[:, 1:].mean(1)], dim=1)
            out.append(features.cpu().numpy())
        return np.concatenate(out)


def embed_sheets(name, items, embedder, rng=None, limit=None):
    path = CACHE / f"{name}.npz"
    if path.exists():
        data = np.load(path, allow_pickle=True)
        return data["x"], data["y"], list(data["keys"])
    xs, ys, keys = [], [], []
    for sheet, answers in items:
        pairs = pairs_for(sheet, rng, limit)
        if not pairs:
            continue
        xs.append(embedder([render(sheet, label, beam) for label, beam in pairs]))
        ys += [int(answers.get(label.id) == beam.id) for label, beam in pairs]
        keys += [(sheet.sheet_id, label.id, beam.id) for label, beam in pairs]
    x = np.concatenate(xs)
    CACHE.mkdir(parents=True, exist_ok=True)
    np.savez(path, x=x, y=np.array(ys), keys=np.array(keys, dtype=object))
    return x, np.array(ys), keys


def match_from_scores(sheet, scores: dict, threshold: float) -> dict:
    labels = [label for label in sheet.labels if is_member_text(label.text)]
    cost = {(lid, bid): -math.log(max(p, 1e-6)) for (lid, bid), p in scores.items()}
    no_match = {label.id: -math.log(threshold) for label in labels}
    matched = assign(labels, sheet.beams, cost, no_match, per_beam=3)
    return {label.id: matched.get(label.id) for label in sheet.labels}


def evaluate(items, keys, probabilities, threshold):
    by_sheet = {}
    for (sheet_id, label_id, beam_id), p in zip(keys, probabilities, strict=True):
        by_sheet.setdefault(sheet_id, {})[(label_id, beam_id)] = float(p)
    return [
        score_sheet(s, a, match_from_scores(s, by_sheet.get(s.sheet_id, {}), threshold))
        for s, a in items
    ]


def groups(items, per_sheet):
    out = {"seen styles": [], "unseen styles": [], "real sheets": []}
    for (sheet, _), counts in zip(items, per_sheet, strict=True):
        style = sheet.meta.get("style")
        key = (
            "real sheets"
            if style == "real"
            else ("unseen styles" if style in ("S6", "S7", "S8") else "seen styles")
        )
        out[key].append(counts)
    # Accuracy (recall) plus precision and F1, from the same totals() the LLM benchmark uses.
    return {k: totals(v) if v else None for k, v in out.items()}


def main():
    from sklearn.linear_model import LogisticRegression

    started = time.time()
    rng = random.Random(0)
    train_all, val_all = load_split("train"), load_split("val")

    def pick(items, n):
        out = []
        for style in ("S1", "S2", "S3", "S4", "S5"):
            out += [it for it in items if it[0].meta["style"] == style][:n]
        return out

    train, val = pick(train_all, TRAIN_PER_FAMILY), pick(val_all, VAL_PER_FAMILY)
    test = build_test_set()
    embedder = Embedder()
    x_train, y_train, _ = embed_sheets("train", train, embedder, rng, LABELS_PER_SHEET)
    x_val, _, val_keys = embed_sheets("val", val, embedder)
    x_test, _, test_keys = embed_sheets("test", test, embedder)
    print(f"{len(y_train)} training pictures; embedded at {time.time() - started:.0f}s", flush=True)

    best = None
    for c in (0.1, 1.0, 10.0):
        layer = LogisticRegression(C=c, max_iter=3000).fit(x_train, y_train)
        p_val = layer.predict_proba(x_val)[:, 1]
        for threshold in (0.02, 0.05, 0.1, 0.2):
            acc = summarize(evaluate(val, val_keys, p_val, threshold))["correct"]
            if best is None or acc > best[0]:
                best = (acc, c, threshold, layer)
    _, c, threshold, layer = best
    dino = groups(test, evaluate(test, test_keys, layer.predict_proba(x_test)[:, 1], threshold))

    # Plan step 2.8: the Phase 1 model retrained on the same 100 sheets.
    train_rows = [sheet_rows(s, a) for s, a in train]
    best_tree = None
    for depth in (4, 6):
        estimator = fit(train_rows, depth, 0, [])
        for t in (0.02, 0.05, 0.1, 0.2):
            model = LabelModel(estimator, [], t)
            acc = summarize([score_sheet(s, a, model.match(s)[0]) for s, a in val])["correct"]
            if best_tree is None or acc > best_tree[0]:
                best_tree = (acc, model)
    tree = groups(test, [score_sheet(s, a, best_tree[1].match(s)[0]) for s, a in test])

    result = {
        "training_sheets": len(train),
        "training_pictures": int(len(y_train)),
        "test_sheets": len(test),
        "real_test_sheets": sum(s.meta.get("style") == "real" for s, _ in test),
        "dino_settings": {"C": c, "no_match_threshold": threshold, "val_correct": best[0]},
        "DINOv2 (frozen) + logistic layer": dino,
        "Trained model, same 100 sheets": tree,
    }
    (OUT / "dino.json").write_text(json.dumps(result, indent=1))
    lines = [
        "# DINOv2 version (plan option 8A)",
        "",
        f"Trained on {len(train)} sheets ({len(y_train)} pictures); tested on the LLM benchmark "
        f"sheets ({len(test)}: crops of generated sheets, and {result['real_test_sheets']} real "
        "sheets).",
        "",
        "Each cell: precision / recall / F1, in percent (recall is the accuracy used elsewhere).",
        "",
        "| Method | Seen styles | Unseen styles | Real sheets |",
        "| --- | --- | --- | --- |",
    ]
    for name in ("DINOv2 (frozen) + logistic layer", "Trained model, same 100 sheets"):
        row = result[name]
        lines.append(
            f"| {name} | "
            + " | ".join(
                f"{100 * row[g]['precision']:.1f} / {100 * row[g]['recall']:.1f} / "
                f"{100 * row[g]['f1']:.1f}"
                for g in ("seen styles", "unseen styles", "real sheets")
            )
            + " |"
        )
    (OUT / "dino.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"done at {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
