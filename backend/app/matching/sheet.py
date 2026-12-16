"""The shared format every label matcher reads: one sheet's labels, beams and thin lines.

Coordinates are page points with y growing downward, as PDF readers report them. A sheet is
stored as one JSON file; the right answers are stored in a separate file, so no method can read
them by accident. IDs are shuffled when a sheet is written, so no method can lean on their order.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from app.domain.units import find_section

BBox = tuple[float, float, float, float]

# Text a beam label can carry: a section size, a camber, stud counts or a top of steel note.
# ASSUMPTION: any other text on a framing plan (grid names, dimensions, end reactions such as 40K,
# section markers, notes) labels no beam, so every matcher leaves it unmatched.
CAMBER = re.compile(r"\b[cC]\s*=\s*\d")
STUDS = re.compile(r"^\(\d{1,3}\)$|^\[\d{1,3}\]$")
TOS = re.compile(r"\bT\.?O\.?S\.?\b")


def is_size_text(text: str) -> bool:
    return find_section(text) is not None


def is_member_text(text: str) -> bool:
    text = text.strip()
    return bool(is_size_text(text) or CAMBER.search(text) or STUDS.match(text) or TOS.search(text))


@dataclass
class Label:
    id: str
    text: str
    bbox: BBox  # x0, top, x1, bottom
    size: float  # font size, roughly the text height in points
    angle: float = 0.0  # 0 for horizontal text, 90 for text written up the page

    @property
    def center(self) -> tuple[float, float]:
        return ((self.bbox[0] + self.bbox[2]) / 2, (self.bbox[1] + self.bbox[3]) / 2)


@dataclass
class Beam:
    id: str
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def length(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    @property
    def angle(self) -> float:
        """Direction in degrees from 0 to 180, where 90 is a beam drawn up the page."""
        return math.degrees(math.atan2(-(self.y2 - self.y1), self.x2 - self.x1)) % 180.0


@dataclass
class Line:
    """A thin line that is not a beam: leader lines, dimension lines, grid lines."""

    x1: float
    y1: float
    x2: float
    y2: float


@dataclass
class Sheet:
    sheet_id: str
    labels: list[Label]
    beams: list[Beam]
    lines: list[Line] = field(default_factory=list)
    meta: dict = field(default_factory=dict)  # style family, source page and the like

    def to_json(self) -> dict:
        return {
            "sheet_id": self.sheet_id,
            "meta": self.meta,
            "labels": [
                {**asdict(label), "bbox": [round(v, 2) for v in label.bbox]}
                for label in self.labels
            ],
            "beams": [
                {
                    key: round(value, 2) if isinstance(value, float) else value
                    for key, value in asdict(beam).items()
                }
                for beam in self.beams
            ],
            "lines": [[round(v, 2) for v in (ln.x1, ln.y1, ln.x2, ln.y2)] for ln in self.lines],
        }

    @classmethod
    def from_json(cls, data: dict) -> Sheet:
        return cls(
            sheet_id=data["sheet_id"],
            meta=data.get("meta", {}),
            labels=[
                Label(
                    id=item["id"],
                    text=item["text"],
                    bbox=tuple(item["bbox"]),
                    size=item["size"],
                    angle=item.get("angle", 0.0),
                )
                for item in data["labels"]
            ],
            beams=[Beam(**item) for item in data["beams"]],
            lines=[Line(*item) for item in data.get("lines", [])],
        )


Answers = dict[str, str | None]  # label id -> beam id, or None for a label that labels no beam
Matches = dict[str, str | None]


def save(sheet: Sheet, answers: Answers, sheet_dir: Path, answer_dir: Path) -> None:
    sheet_dir.mkdir(parents=True, exist_ok=True)
    answer_dir.mkdir(parents=True, exist_ok=True)
    (sheet_dir / f"{sheet.sheet_id}.json").write_text(json.dumps(sheet.to_json()))
    (answer_dir / f"{sheet.sheet_id}.json").write_text(json.dumps(answers))


def load_sheet(path: Path) -> Sheet:
    return Sheet.from_json(json.loads(path.read_text()))


def load_answers(path: Path) -> Answers:
    return json.loads(path.read_text())


# ---------------------------------------------------------------------------------------------
# Geometry


def point_segment_distance(px: float, py: float, beam: Beam | Line) -> float:
    dx, dy = beam.x2 - beam.x1, beam.y2 - beam.y1
    length2 = dx * dx + dy * dy
    t = (
        0.0
        if length2 == 0
        else max(0.0, min(1.0, ((px - beam.x1) * dx + (py - beam.y1) * dy) / length2))
    )
    return math.hypot(px - (beam.x1 + t * dx), py - (beam.y1 + t * dy))


def _segments_cross(a, b, c, d) -> bool:
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return (orient(a, b, c) * orient(a, b, d) < 0) and (orient(c, d, a) * orient(c, d, b) < 0)


def bbox_segment_distance(bbox: BBox, beam: Beam | Line) -> float:
    """Shortest distance from a text box to a line segment; 0 when they touch or overlap."""
    x0, y0, x1, y1 = bbox
    inside = (x0 <= beam.x1 <= x1 and y0 <= beam.y1 <= y1) or (
        x0 <= beam.x2 <= x1 and y0 <= beam.y2 <= y1
    )
    if inside:
        return 0.0
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    p, q = (beam.x1, beam.y1), (beam.x2, beam.y2)
    for i in range(4):
        if _segments_cross(p, q, corners[i], corners[(i + 1) % 4]):
            return 0.0
    best = min(point_segment_distance(cx, cy, beam) for cx, cy in corners)
    for px, py in (p, q):
        dx = max(x0 - px, 0.0, px - x1)
        dy = max(y0 - py, 0.0, py - y1)
        best = min(best, math.hypot(dx, dy))
    return best


@dataclass(frozen=True)
class Relation:
    """Where a label sits relative to one beam, in the beam's own frame."""

    gap: float  # shortest distance from the text box to the beam, in points
    offset: float  # signed distance from the beam's line to the label's center, in points
    along: float  # position of the label's center along the beam: 0 at one end, 1 at the other
    past_end: float  # how far the label's center lies beyond the beam's ends, in points
    text_angle: float  # angle between the text and the beam, 0 to 90 degrees


def relation(label: Label, beam: Beam) -> Relation:
    cx, cy = label.center
    dx, dy = beam.x2 - beam.x1, beam.y2 - beam.y1
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    # Orient each beam the same way, so "which side" means the same thing on every beam:
    # left to right for horizontal beams, bottom to top for vertical ones.
    if ux < -1e-9 or (abs(ux) <= 1e-9 and uy > 0):
        ux, uy = -ux, -uy
        start_x, start_y = beam.x2, beam.y2
    else:
        start_x, start_y = beam.x1, beam.y1
    rx, ry = cx - start_x, cy - start_y
    along_pts = rx * ux + ry * uy
    # Normal pointing up the page for a horizontal beam and left for a vertical one.
    offset = rx * uy - ry * ux
    past = max(0.0, -along_pts, along_pts - length)
    diff = abs((label.angle - beam.angle) % 180.0)
    return Relation(
        gap=bbox_segment_distance(label.bbox, beam),
        offset=offset,
        along=along_pts / length,
        past_end=past,
        text_angle=min(diff, 180.0 - diff),
    )


def candidates(label: Label, beams: list[Beam], k: int) -> list[tuple[Beam, float]]:
    """The k beams closest to a label, with their gaps, closest first."""
    pool = beams
    if len(beams) > 2 * k:
        # Prefilter by the distance from the label's center, which is within half the box's
        # diagonal of the true gap, so no beam among the k closest is dropped.
        coords = np.array([(b.x1, b.y1, b.x2, b.y2) for b in beams])
        cx, cy = label.center
        dx, dy = coords[:, 2] - coords[:, 0], coords[:, 3] - coords[:, 1]
        length2 = np.maximum(dx * dx + dy * dy, 1e-9)
        t = np.clip(((cx - coords[:, 0]) * dx + (cy - coords[:, 1]) * dy) / length2, 0.0, 1.0)
        center = np.hypot(cx - coords[:, 0] - t * dx, cy - coords[:, 1] - t * dy)
        x0, y0, x1, y1 = label.bbox
        half_diagonal = math.hypot(x1 - x0, y1 - y0) / 2
        limit = np.partition(center, k - 1)[k - 1] + half_diagonal
        pool = [beams[i] for i in np.flatnonzero(center <= limit + 1e-6)]
    gaps = sorted(((bbox_segment_distance(label.bbox, b), b) for b in pool), key=lambda g: g[0])
    return [(beam, gap) for gap, beam in gaps[:k]]


def has_leader(label: Label, beam: Beam, lines: list[Line], tolerance: float) -> bool:
    """True when a thin line runs from the label's box to the beam."""
    for line in lines:
        for (ax, ay), (bx, by) in (
            ((line.x1, line.y1), (line.x2, line.y2)),
            ((line.x2, line.y2), (line.x1, line.y1)),
        ):
            near_label = bbox_segment_distance(label.bbox, Line(ax, ay, ax, ay)) <= tolerance
            if near_label and point_segment_distance(bx, by, beam) <= tolerance:
                return True
    return False
