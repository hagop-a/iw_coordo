"""Hand-written label matchers: the rules a trained model has to beat.

Rule 1 is what Coordo's drawing reader does today. The others are stronger rules a reader could
write in a few lines, so a win for the model is a win over more than a strawman.
"""

from __future__ import annotations

import statistics
from collections import defaultdict

import numpy as np
from scipy.optimize import linear_sum_assignment

from app.matching.sheet import (
    Beam,
    Label,
    Matches,
    Sheet,
    bbox_segment_distance,
    candidates,
    is_member_text,
    is_size_text,
    relation,
)

# Coordo's reader: the nearest member within 20 points, and a tie within 1 point is no match.
RULE1_MAX_GAP = 20.0
RULE1_TIE = 1.0
NO_MATCH = 1e6


def _eligible(label: Label, beams: list[Beam]) -> list[Beam]:
    # Text written up the page runs along its member, so it can only label a vertical member.
    # Horizontal text can label either (drawings.py makes the same assumption).
    if abs(label.angle - 90) < 1:
        return [b for b in beams if 45 <= b.angle <= 135]
    return beams


def nearest(sheet: Sheet, max_gap: float | None = RULE1_MAX_GAP) -> Matches:
    """Rules 1 and 2: each label goes to the closest beam. Rule 1 caps the gap; Rule 2 does not."""
    matches: Matches = {}
    for label in sheet.labels:
        matches[label.id] = None
        pool = _eligible(label, sheet.beams)
        if not is_member_text(label.text) or not pool:
            continue
        ranked = candidates(label, pool, 2)
        best_beam, best_gap = ranked[0]
        if max_gap is not None and best_gap > max_gap:
            continue
        if len(ranked) > 1 and ranked[1][1] - best_gap < RULE1_TIE:
            continue
        matches[label.id] = best_beam.id
    return matches


def rule1(sheet: Sheet) -> Matches:
    return nearest(sheet, RULE1_MAX_GAP)


def rule2(sheet: Sheet) -> Matches:
    return nearest(sheet, None)


def assign(
    labels: list[Label],
    beams: list[Beam],
    cost: dict[tuple[str, str], float],
    no_match_cost: dict[str, float],
    per_beam: int = 2,
    second_penalty: float = 0.0,
) -> Matches:
    """Pair labels with beams at least total cost. A beam takes up to per_beam labels (a size and
    a camber or top of steel line), and a label may stay unmatched at its no_match_cost."""
    if not labels:
        return {}
    columns = [(beam.id, copy) for beam in beams for copy in range(per_beam)]
    matrix = np.full((len(labels), len(columns) + len(labels)), NO_MATCH)
    index = {key: i for i, key in enumerate(columns)}
    for row, label in enumerate(labels):
        for copy in range(per_beam):
            for beam in beams:
                value = cost.get((label.id, beam.id))
                if value is not None:
                    matrix[row, index[(beam.id, copy)]] = value + copy * second_penalty
        matrix[row, len(columns) + row] = no_match_cost[label.id]
    rows, cols = linear_sum_assignment(matrix)
    matches: Matches = {label.id: None for label in labels}
    for row, col in zip(rows, cols, strict=True):
        if col < len(columns) and matrix[row, col] < NO_MATCH:
            matches[labels[row].id] = columns[col][0]
    return matches


def rule3(sheet: Sheet, k: int = 8) -> Matches:
    """Rule 3: optimal matching. All labels and beams are paired at once to minimize the total
    gap measured in text heights, so two labels cannot both claim the same beam's size."""
    labels = [label for label in sheet.labels if is_member_text(label.text)]
    cost = {}
    for label in labels:
        for beam, gap in candidates(label, _eligible(label, sheet.beams), k):
            cost[(label.id, beam.id)] = gap / max(label.size, 1.0)
    # Unmatched only when there is nowhere left to go.
    no_match = {label.id: NO_MATCH / 2 for label in labels}
    matches = assign(labels, sheet.beams, cost, no_match, second_penalty=0.5)
    return {label.id: matches.get(label.id) for label in sheet.labels}


# ---------------------------------------------------------------------------------------------
# Rule 4: the sheet's own placement pattern


def orientation(beam: Beam) -> str:
    return "v" if 45 <= beam.angle <= 135 else "h"


def sheet_pattern(sheet: Sheet, first_pass: Matches) -> dict[str, tuple[float, float]]:
    """The usual offset of a label from its beam on this sheet, for horizontal and vertical beams.

    Offsets are signed and measured in text heights, from each label's provisional beam. The
    median is robust to the few labels the provisional pass got wrong."""
    beams = {beam.id: beam for beam in sheet.beams}
    offsets: dict[str, list[float]] = defaultdict(list)
    for label in sheet.labels:
        beam = beams.get(first_pass.get(label.id) or "")
        if beam is None or not is_size_text(label.text):
            continue
        offsets[orientation(beam)].append(relation(label, beam).offset / max(label.size, 1.0))
    pattern = {}
    for kind, values in offsets.items():
        median = statistics.median(values)
        spread = statistics.median(abs(v - median) for v in values) if len(values) > 1 else 1.0
        pattern[kind] = (median, max(spread, 0.25))
    return pattern


def rule4(sheet: Sheet, k: int = 8, rounds: int = 2) -> Matches:
    """Rule 4: find the sheet's most common label offset, then match every label using it.

    Each label goes to the candidate whose offset is closest to the sheet's usual one, plus a
    penalty for sitting past the beam's end. Assignment is optimal across the sheet, as in Rule 3.
    """
    labels = [label for label in sheet.labels if is_member_text(label.text)]
    matches = rule2(sheet)
    for _ in range(rounds):
        pattern = sheet_pattern(sheet, matches)
        cost = {}
        for label in labels:
            h = max(label.size, 1.0)
            for beam, _gap in candidates(label, _eligible(label, sheet.beams), k):
                rel = relation(label, beam)
                median, spread = pattern.get(orientation(beam), (0.0, 1.0))
                cost[(label.id, beam.id)] = (
                    abs(rel.offset / h - median) / (spread + 0.5) + 2.0 * rel.past_end / h
                )
        no_match = {label.id: NO_MATCH / 2 for label in labels}
        assigned = assign(labels, sheet.beams, cost, no_match, second_penalty=0.5)
        matches = {label.id: assigned.get(label.id) for label in sheet.labels}
    return matches


RULES = {
    "Rule 1: nearest beam, 20-point limit": rule1,
    "Rule 2: nearest beam, no limit": rule2,
    "Rule 3: optimal matching": rule3,
    "Rule 4: sheet pattern": rule4,
}

__all__ = ["RULES", "assign", "bbox_segment_distance", "rule1", "rule2", "rule3", "rule4"]
