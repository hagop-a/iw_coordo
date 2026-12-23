#!/usr/bin/env python3
"""Score found beams against human beam boxes (SDD4 full size, `_annotations_completed.coco.json`).

Scoring rule from `data/structural_drawing_4_fullsize/README.md`: boxes marked `"uncertain": true`
are ignored. Missing one is not a miss, and a found beam that matches only an uncertain box is not
a false alarm. Found beams are matched to the certain boxes first, then to the uncertain ones.

Boxes are COCO `[x, y, width, height]` in full-size pixels. A found beam matches a true box when
their overlap (intersection over union) is at least `min_iou`. Each true box matches at most one
found beam, best overlap first.

ASSUMPTION: "no box" means "not a beam" only on the 37 steel plans that were checked by hand; on
other drawings the boxes are incomplete, so false alarms there are not meaningful and only recall
should be reported (`recall_only=True`).
"""

from __future__ import annotations

from dataclasses import dataclass

Box = tuple[float, float, float, float]


def iou(a: Box, b: Box) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / (aw * ah + bw * bh - inter)


@dataclass
class BeamScore:
    found: int  # certain beams matched
    missed: int  # certain beams not matched
    false_alarms: int | None  # found beams matching nothing; None when recall_only
    ignored: int  # found beams matching only an uncertain box

    @property
    def recall(self) -> float:
        total = self.found + self.missed
        return self.found / total if total else 1.0

    @property
    def precision(self) -> float | None:
        if self.false_alarms is None:
            return None
        total = self.found + self.false_alarms
        return self.found / total if total else 1.0


def _greedy(predicted: list[Box], truth: list[Box], min_iou: float) -> set[int]:
    """Indices of predicted boxes matched one-to-one to `truth`, best overlap first."""
    pairs = sorted(
        (
            (iou(p, t), i, j)
            for i, p in enumerate(predicted)
            for j, t in enumerate(truth)
            if iou(p, t) >= min_iou
        ),
        reverse=True,
    )
    used_p: set[int] = set()
    used_t: set[int] = set()
    for _, i, j in pairs:
        if i not in used_p and j not in used_t:
            used_p.add(i)
            used_t.add(j)
    return used_p


def score_image(
    predicted: list[Box],
    annotations: list[dict],
    min_iou: float = 0.5,
    beam_category: int = 1,
    recall_only: bool = False,
) -> BeamScore:
    """Score one drawing. `annotations` are that image's COCO entries (any category)."""
    beams = [a for a in annotations if a["category_id"] == beam_category]
    certain = [tuple(a["bbox"]) for a in beams if not a.get("uncertain")]
    uncertain = [tuple(a["bbox"]) for a in beams if a.get("uncertain")]

    hit_certain = _greedy(predicted, certain, min_iou)
    rest = [i for i in range(len(predicted)) if i not in hit_certain]
    hit_uncertain = _greedy([predicted[i] for i in rest], uncertain, min_iou)

    found = len(hit_certain)
    leftover = len(rest) - len(hit_uncertain)
    return BeamScore(
        found=found,
        missed=len(certain) - found,
        false_alarms=None if recall_only else leftover,
        ignored=len(hit_uncertain),
    )


def _self_check() -> None:
    anns = [
        {"category_id": 1, "bbox": [0, 0, 100, 10]},
        {"category_id": 1, "bbox": [0, 50, 100, 10]},
        {"category_id": 1, "bbox": [0, 100, 100, 10], "uncertain": True},
        {"category_id": 3, "bbox": [200, 0, 10, 100]},  # a wall, never scored
    ]
    # Finds one certain beam and the uncertain one, plus one stray box.
    s = score_image([(0, 0, 100, 10), (0, 100, 100, 10), (300, 300, 50, 10)], anns)
    assert (s.found, s.missed, s.false_alarms, s.ignored) == (1, 1, 1, 1), s
    # Missing the uncertain box costs nothing.
    s = score_image([(0, 0, 100, 10), (0, 50, 100, 10)], anns)
    assert (s.found, s.missed, s.false_alarms, s.ignored) == (2, 0, 0, 0), s
    assert s.recall == 1.0 and s.precision == 1.0
    # A box overlapping both a certain and an uncertain beam goes to the certain one.
    anns2 = [
        {"category_id": 1, "bbox": [0, 0, 100, 10], "uncertain": True},
        {"category_id": 1, "bbox": [0, 2, 100, 10]},
    ]
    s = score_image([(0, 1, 100, 10)], anns2)
    assert (s.found, s.missed, s.ignored) == (1, 0, 0), s
    assert score_image([(9, 9, 1, 1)], anns, recall_only=True).false_alarms is None
    print("beam_score self-check passed")


if __name__ == "__main__":
    _self_check()
