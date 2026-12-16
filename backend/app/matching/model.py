"""A trained label matcher: gradient-boosted trees score each label-beam pair from geometric clues.

Each label is paired with its K closest beams. Every pair becomes one row of clues (distance,
side, position along the beam, competition from other beams, the sheet's usual placement, and
leader lines). The model scores each row; optimal matching then turns scores into one beam per
label, or no match when every score is low.

Distances are divided by the label's text height, so a sheet drawn at another scale still looks
familiar to the model.
"""

from __future__ import annotations

import math
import pickle
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.matching.rules import _eligible, assign, orientation, rule2, sheet_pattern
from app.matching.sheet import (
    Answers,
    Label,
    Line,
    Matches,
    Sheet,
    bbox_segment_distance,
    candidates,
    is_member_text,
    point_segment_distance,
    relation,
)

K = 8
FEATURES = [
    "gap_h",  # shortest distance from the text box to the beam, in text heights
    "abs_offset_h",  # distance from the beam's line to the label's center
    "side",  # +1 above or left of the beam, -1 below or right
    "along",  # where along the beam the label sits, 0 to 1
    "past_end_h",  # how far past the beam's end the label sits
    "text_angle",  # 0 when text runs along the beam, 1 when across it
    "beam_vertical",
    "label_rotated",
    "beam_length_h",
    "rank",  # 0 for the closest candidate
    "gap_minus_best_other_h",  # negative when this beam is closer than every other candidate
    "gap_ratio",  # this gap over the best other candidate's gap
    "close_rivals",  # other candidates within one text height of this gap
    "pattern_dev",  # distance from the sheet's usual offset, in spreads
    "pattern_side_match",  # 1 when the label is on the sheet's usual side for this orientation
    "pattern_dev_minus_best_other",
    "pattern_rank",
    "leader",  # a thin line runs from the label to this beam
    "label_has_leader",  # a thin line runs from the label to some candidate
]
PATTERN = ["pattern_dev", "pattern_side_match", "pattern_dev_minus_best_other", "pattern_rank"]
LEADER = ["leader", "label_has_leader"]


@dataclass
class PairRows:
    """The candidate pairs of one sheet: one row of clues per label-beam pair."""

    sheet_id: str
    pairs: list[tuple[str, str]] = field(default_factory=list)
    rows: list[list[float]] = field(default_factory=list)
    targets: list[int] = field(default_factory=list)

    @property
    def x(self) -> np.ndarray:
        return np.asarray(self.rows, dtype=float).reshape(-1, len(FEATURES))


def _touching_lines(label: Label, lines: list[Line], tolerance: float) -> list[tuple]:
    """The far ends of thin lines that start at this label's box."""
    ends = []
    x0, y0, x1, y1 = label.bbox
    for line in lines:
        for (ax, ay), (bx, by) in (
            ((line.x1, line.y1), (line.x2, line.y2)),
            ((line.x2, line.y2), (line.x1, line.y1)),
        ):
            dx = max(x0 - ax, 0.0, ax - x1)
            dy = max(y0 - ay, 0.0, ay - y1)
            if math.hypot(dx, dy) <= tolerance:
                ends.append((bx, by))
    return ends


def _included(label: Label, include: set[str] | None) -> bool:
    """Labels to match: those Coordo recognized as beam labels when it says, else member text."""
    return label.id in include if include is not None else is_member_text(label.text)


def sheet_rows(
    sheet: Sheet, answers: Answers | None = None, k: int = K, include: set[str] | None = None
) -> PairRows:
    out = PairRows(sheet.sheet_id)
    pattern = sheet_pattern(sheet, rule2(sheet))
    for label in sheet.labels:
        if not _included(label, include):
            continue
        pool = _eligible(label, sheet.beams)
        if not pool:
            continue
        h = max(label.size, 1.0)
        found = candidates(label, pool, k)
        gaps = [gap for _, gap in found]
        rels = [relation(label, beam) for beam, _ in found]
        devs, side_ok = [], []
        for (beam, _), rel in zip(found, rels, strict=True):
            median, spread = pattern.get(orientation(beam), (0.0, 1.0))
            devs.append(abs(rel.offset / h - median) / (spread + 0.5))
            side_ok.append(float(np.sign(rel.offset) == np.sign(median)))
        dev_order = np.argsort(np.argsort(devs))
        tolerance = 0.6 * h + 1.0
        ends = _touching_lines(label, sheet.lines, tolerance)
        leaders = [
            float(any(point_segment_distance(bx, by, beam) <= tolerance for bx, by in ends))
            for beam, _ in found
        ]
        any_leader = float(any(leaders))
        for i, ((beam, gap), rel) in enumerate(zip(found, rels, strict=True)):
            others = gaps[:i] + gaps[i + 1 :]
            best_other = min(others) if others else 50.0 * h
            other_devs = devs[:i] + devs[i + 1 :]
            out.rows.append(
                [
                    gap / h,
                    abs(rel.offset) / h,
                    float(np.sign(rel.offset)),
                    min(max(rel.along, -1.0), 2.0),
                    rel.past_end / h,
                    rel.text_angle / 90.0,
                    float(orientation(beam) == "v"),
                    float(abs(label.angle - 90) < 1),
                    beam.length / h,
                    float(i),
                    (gap - best_other) / h,
                    gap / (best_other + 0.5),
                    float(sum(abs(g - gap) <= h for g in others)),
                    devs[i],
                    side_ok[i],
                    devs[i] - (min(other_devs) if other_devs else 10.0),
                    float(dev_order[i]),
                    leaders[i],
                    any_leader,
                ]
            )
            out.pairs.append((label.id, beam.id))
            if answers is not None:
                out.targets.append(int(answers.get(label.id) == beam.id))
    return out


def drop(x: np.ndarray, removed: list[str]) -> np.ndarray:
    keep = [i for i, name in enumerate(FEATURES) if name not in removed]
    return x[:, keep]


@dataclass
class LabelModel:
    """A fitted scorer plus the settings that turn its scores into matches."""

    estimator: object
    removed: list[str] = field(default_factory=list)
    no_match_threshold: float = 0.1  # pairs scoring below this are not worth matching
    confidence_cutoff: float = 0.0  # matches scoring below this are sent to review in Coordo
    k: int = K
    info: dict = field(default_factory=dict)

    def scores(self, rows: PairRows) -> np.ndarray:
        if not rows.rows:
            return np.zeros(0)
        return self.estimator.predict_proba(drop(rows.x, self.removed))[:, 1]

    def match(
        self, sheet: Sheet, rows: PairRows | None = None, include: set[str] | None = None
    ) -> tuple[Matches, dict[str, float]]:
        """Each label's beam (or None), and the model's score for that choice."""
        rows = rows or sheet_rows(sheet, k=self.k, include=include)
        probabilities = self.scores(rows)
        cost, score = {}, {}
        for (label_id, beam_id), p in zip(rows.pairs, probabilities, strict=True):
            cost[(label_id, beam_id)] = -math.log(max(p, 1e-6))
            score[(label_id, beam_id)] = float(p)
        labels = [label for label in sheet.labels if _included(label, include)]
        no_match = {label.id: -math.log(max(self.no_match_threshold, 1e-6)) for label in labels}
        matched = assign(labels, sheet.beams, cost, no_match, per_beam=3)
        matches: Matches = {label.id: matched.get(label.id) for label in sheet.labels}
        confidence = {
            label_id: score.get((label_id, beam_id), 0.0)
            for label_id, beam_id in matches.items()
            if beam_id is not None
        }
        return matches, confidence

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(self))

    @staticmethod
    def load(path: Path) -> LabelModel:
        # The file is one this project trained and saved; never load a model file from elsewhere.
        return pickle.loads(path.read_bytes())


__all__ = [
    "FEATURES",
    "LEADER",
    "PATTERN",
    "LabelModel",
    "PairRows",
    "bbox_segment_distance",
    "drop",
    "sheet_rows",
]
