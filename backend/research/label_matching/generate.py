#!/usr/bin/env python3
"""Generate synthetic steel framing plans in the shared label-matching format.

Every sheet is a random building layout drawn in one of eight label style families. The answer
for each label (which beam it belongs to) is written at the moment the label is placed, so the
answers are exact. Styles S1-S5 are used for training; S6-S8 are held out to test style changes.

Run from backend/:  python research/label_matching/generate.py [--out DIR] [--scale-down N]
"""

from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from app.matching.sheet import (  # noqa: E402
    Beam,
    Label,
    Line,
    Sheet,
    bbox_segment_distance,
    save,
)

TRAIN_STYLES = ["S1", "S2", "S3", "S4", "S5"]
HIDDEN_STYLES = ["S6", "S7", "S8"]
STYLE_NAMES = {
    "S1": "Close and centered",
    "S2": "Close, random spot",
    "S3": "Above or left",
    "S4": "Two-line labels",
    "S5": "Mixed spacing",
    "S6": "Far offset",
    "S7": "Unrotated text",
    "S8": "Crowded with leader lines",
}
# Sheets per split. Seeds never overlap between splits, so no layout appears twice.
SPLITS = {
    "train": (TRAIN_STYLES, 240, 1_000_000),
    "val": (TRAIN_STYLES, 40, 2_000_000),
    "test_seen": (TRAIN_STYLES, 40, 3_000_000),
    "test_unseen": (HIDDEN_STYLES, 100, 4_000_000),
}

GIRDERS = ["W21x44", "W24x55", "W24x62", "W24x68", "W27x84", "W21x50", "W18x40", "W30x99"]
BEAMS = ["W12x14", "W12x19", "W14x22", "W16x26", "W16x31", "W18x35", "W18x40", "W21x44"]
CAMBERS = ['3/4"', '1"', '1/2"', '1 1/4"', '1 1/2"']
CHAR_WIDTH = 0.55  # Helvetica's average glyph width, in ems


@dataclass
class Member:
    x1: float
    y1: float
    x2: float
    y2: float
    girder: bool

    @property
    def vertical(self) -> bool:
        return abs(self.x2 - self.x1) < abs(self.y2 - self.y1)


class Builder:
    def __init__(self, style: str, seed: int, mixed_sides: float = 0.0):
        self.rng = random.Random(seed)
        self.style = style
        self.seed = seed
        self.labels: list[tuple[Label, int | None]] = []  # label, index of its member
        self.lines: list[Line] = []
        rng = self.rng
        # Variation inside every family: drawing scale, text size, how close labels sit.
        self.scale = rng.choice([4.5, 6.75, 9.0, 12.0])  # points per foot
        self.text = rng.uniform(5.5, 9.0)
        self.gap = rng.uniform(0.2, 0.8) * self.text
        self.upper = rng.random() < 0.3  # W18X35 instead of W18x35
        self.studs = rng.random() < 0.5
        if style == "S6":
            self.gap = rng.uniform(2.5, 4.5) * self.text
        # Which side labels sit on: above horizontal beams and left of vertical ones, except S3.
        self.side = -1 if style == "S3" else 1
        # Post-hoc v2 only: the share of labels drawn on the other side of their beam, as real
        # drafters do. v1 (the frozen model) was trained with 0.
        self.mixed_sides = mixed_sides
        self.sheet_side = self.side

    # -- layout ---------------------------------------------------------------------------------

    def layout(self) -> list[Member]:
        rng = self.rng
        nx, ny = rng.randint(3, 6), rng.randint(2, 5)
        xs = [0.0]
        for _ in range(nx):
            xs.append(xs[-1] + rng.choice(range(20, 41, 2)))
        ys = [0.0]
        for _ in range(ny):
            ys.append(ys[-1] + rng.choice(range(20, 41, 2)))
        self.xs, self.ys = xs, ys
        members = []
        for y in ys:
            for a, b in zip(xs, xs[1:], strict=False):
                members.append(Member(a, y, b, y, True))
        for x in xs:
            for a, b in zip(ys, ys[1:], strict=False):
                members.append(Member(x, a, x, b, True))
        main_vertical = rng.random() < 0.5
        # Infill must leave room for a label between beams: gap, text and a clear margin.
        min_spacing_ft = (2 * self.text + self.gap + 6) / self.scale
        if self.style == "S6":
            min_spacing_ft = (self.gap + 3 * self.text + 6) / self.scale / 0.8
        for xa, xb in zip(xs, xs[1:], strict=False):
            for ya, yb in zip(ys, ys[1:], strict=False):
                vertical = main_vertical if rng.random() < 0.8 else not main_vertical
                lo, hi = (xa, xb) if vertical else (ya, yb)
                span = hi - lo
                most = max(int(span / min_spacing_ft) - 1, 0)
                count = min(rng.randint(2, 5), most)
                if count == 0:
                    continue
                if self.style == "S5":
                    positions = self._uneven(lo, hi, count, min_spacing_ft)
                else:
                    positions = [lo + span * (i + 1) / (count + 1) for i in range(count)]
                for p in positions:
                    if vertical:
                        members.append(Member(p, ya, p, yb, False))
                    else:
                        members.append(Member(xa, p, xb, p, False))
        return members

    def _uneven(self, lo, hi, count, min_spacing):
        """Mixed spacing: beams bunched in places, as at openings and heavy loads."""
        for _ in range(50):
            positions = sorted(
                self.rng.uniform(lo + min_spacing, hi - min_spacing) for _ in range(count)
            )
            spaced = all(
                b - a >= min_spacing for a, b in zip(positions, positions[1:], strict=False)
            )
            if spaced:
                return positions
        span = hi - lo
        return [lo + span * (i + 1) / (count + 1) for i in range(count)]

    def page(self, x_ft: float, y_ft: float) -> tuple[float, float]:
        # Page points, y downward, with a margin for grid bubbles.
        return 150 + x_ft * self.scale, 150 + (self.ys[-1] - y_ft) * self.scale

    # -- labels ---------------------------------------------------------------------------------

    def label_lines(self, member: Member) -> list[str]:
        rng = self.rng
        size = rng.choice(GIRDERS if member.girder else BEAMS)
        if self.upper:
            size = size.upper()
        studs = f"({rng.randint(6, 48)})" if self.studs and rng.random() < 0.7 else ""
        camber = f"c={rng.choice(CAMBERS)}" if rng.random() < 0.35 else ""
        if self.style == "S4":
            second = " ".join(part for part in (studs, camber) if part) or f"({rng.randint(6, 48)})"
            return [size, second]
        first = " ".join(part for part in (size, studs, camber) if part)
        lines = [first]
        if rng.random() < 0.03:
            lines.append(f'TOS -{rng.choice(["1 1/2", "3", "6"])}"')
        return lines

    def text_box(self, text: str, rotated: bool, cx: float, cy: float) -> tuple:
        width = len(text) * self.text * CHAR_WIDTH
        w, h = (self.text, width) if rotated else (width, self.text)
        return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    def place(self, member: Member, index: int, beams: list[Beam], members: list[Member]):
        rng = self.rng
        texts = self.label_lines(member)
        (x1, y1), (x2, y2) = self.page(member.x1, member.y1), self.page(member.x2, member.y2)
        vertical = member.vertical
        # S7 writes horizontal text beside vertical beams; every other family writes it up the page.
        rotated = vertical and self.style != "S7"
        leader = False
        push = 0.0
        if self.style == "S8" and rng.random() < 0.6:
            leader, push = True, rng.uniform(2.0, 6.0) * self.text
        elif self.style in TRAIN_STYLES and rng.random() < 0.08:
            leader, push = True, rng.uniform(1.5, 3.0) * self.text

        own = beams[index]
        self.side = self.sheet_side
        if self.mixed_sides and rng.random() < self.mixed_sides:
            self.side = -self.sheet_side
        for _attempt in range(40):
            if self.style == "S1":
                t = 0.5 + rng.uniform(-0.05, 0.05) if _attempt < 5 else rng.uniform(0.15, 0.85)
            else:
                t = rng.uniform(0.12, 0.88)
            gap = max(0.5, self.gap + rng.uniform(-0.15, 0.15) * self.text) + push
            shift = rng.uniform(-3, 3) * self.text if leader and self.style == "S8" else 0.0
            boxes = self._boxes(texts, rotated, vertical, x1, y1, x2, y2, t, gap, shift)
            if not self._clear(boxes, own, beams) or self._overlaps_text(boxes):
                continue
            if self.style == "S6" and not self._solvable(boxes[0], own, beams):
                continue
            break
        else:
            return  # No clear spot: a drafter would move the label elsewhere; leave it off.
        for text, box in zip(texts, boxes, strict=True):
            angle = 90.0 if rotated else 0.0
            self.labels.append((Label("", text, box, round(self.text, 2), angle), index))
        if leader:
            box = boxes[0]
            bx = x1 + (x2 - x1) * t
            by = y1 + (y2 - y1) * t
            # From the middle of the label's edge that faces the beam, to the beam.
            if vertical:
                ax = box[2] if box[2] <= bx else box[0]
                ay = (box[1] + box[3]) / 2
            else:
                ax = (box[0] + box[2]) / 2
                ay = box[3] if box[3] <= by else box[1]
            self.lines.append(Line(ax, ay, bx, by))

    def _boxes(self, texts, rotated, vertical, x1, y1, x2, y2, t, gap, shift):
        boxes = []
        cx = x1 + (x2 - x1) * t
        cy = y1 + (y2 - y1) * t
        stack = gap
        for text in texts:
            width = len(text) * self.text * CHAR_WIDTH
            if vertical:
                across = self.text if rotated else width  # how far the text reaches from the beam
                along_len = width if rotated else self.text
                # side +1 is left of a vertical beam
                near = cx - self.side * stack
                center_x = near - self.side * across / 2
                center_y = cy + shift
                box = (
                    center_x - across / 2,
                    center_y - along_len / 2,
                    center_x + across / 2,
                    center_y + along_len / 2,
                )
                stack += across + 1.5
            else:
                near = cy - self.side * stack  # side +1 is above, which is smaller y
                center_y = near - self.side * self.text / 2
                center_x = cx + shift
                box = (
                    center_x - width / 2,
                    center_y - self.text / 2,
                    center_x + width / 2,
                    center_y + self.text / 2,
                )
                stack += self.text + 1.5
            boxes.append(box)
        return boxes

    def _clear(self, boxes, own: Beam, beams: list[Beam]) -> bool:
        """Drafters keep text off the lines: no box may touch any beam, its own included."""
        margin = 0.3
        for box in boxes:
            grown = (box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin)
            if any(bbox_segment_distance(grown, beam) == 0.0 for beam in beams):
                return False
        return True

    def _overlaps_text(self, boxes, margin: float = 1.0) -> bool:
        for box in boxes:
            for other, _ in self.labels:
                o = other.bbox
                if (
                    box[0] < o[2] + margin
                    and o[0] < box[2] + margin
                    and box[1] < o[3] + margin
                    and o[1] < box[3] + margin
                ):
                    return True
        return False

    def _solvable(self, box, own: Beam, beams: list[Beam]) -> bool:
        """S6 is capped so a person can still tell: the label's own beam must stay clearly the
        closest, at no more than 80% of the gap to any other beam."""
        own_gap = bbox_segment_distance(box, own)
        others = [bbox_segment_distance(box, b) for b in beams if b is not own]
        return not others or own_gap <= 0.8 * min(others)

    # -- distractors ----------------------------------------------------------------------------

    def distractors(self, beams: list[Beam]) -> None:
        rng = self.rng
        letters = [chr(ord("A") + i) for i in range(len(self.xs))]
        numbers = [str(i + 1) for i in range(len(self.ys))]
        top, bottom = self.page(0, self.ys[-1])[1], self.page(0, 0)[1]
        left, right = self.page(0, 0)[0], self.page(self.xs[-1], 0)[0]
        bubble = 4 * self.text
        for name, x in zip(letters, self.xs, strict=True):
            px = self.page(x, 0)[0]
            self.lines.append(Line(px, top - bubble, px, bottom + 10))
            self._text(name, px, top - bubble - self.text)
        for name, y in zip(numbers, self.ys, strict=True):
            py = self.page(0, y)[1]
            self.lines.append(Line(left - bubble, py, right + 10, py))
            self._text(name, left - bubble - self.text, py)
        # Dimension strings and lines above the plan.
        dim_y = top - bubble / 2
        self.lines.append(Line(left, dim_y, right, dim_y))
        for a, b in zip(self.xs, self.xs[1:], strict=False):
            self._text(
                f"{int(b - a)}'-0\"",
                (self.page(a, 0)[0] + self.page(b, 0)[0]) / 2,
                dim_y - self.text,
            )
        # End reactions such as 40K near beam ends, and section markers, as on real sheets.
        for beam in beams:
            if rng.random() < 0.25:
                t = rng.choice([0.04, 0.96])
                x = beam.x1 + (beam.x2 - beam.x1) * t
                y = beam.y1 + (beam.y2 - beam.y1) * t
                self._text(
                    f"{rng.randint(2, 12) * 5}K",
                    x - 1.5 * self.text,
                    y - 1.2 * self.text,
                    check=beams,
                )
        for _ in range(rng.randint(0, 3)):
            x = rng.uniform(left, right)
            y = rng.uniform(top, bottom)
            self._text(
                f"{rng.randint(1, 12)}/S{rng.randint(3, 6)}.{rng.randint(0, 2)}0", x, y, check=beams
            )

    def _text(self, text, cx, cy, check=None):
        box = self.text_box(text, False, cx, cy)
        if check and any(bbox_segment_distance(box, beam) == 0.0 for beam in check):
            return
        if self._overlaps_text([box]):
            return
        self.labels.append((Label("", text, box, round(self.text, 2), 0.0), None))

    # -- sheet ----------------------------------------------------------------------------------

    def build(self, sheet_id: str) -> tuple[Sheet, dict]:
        members = self.layout()
        beams = []
        for member in members:
            (x1, y1), (x2, y2) = self.page(member.x1, member.y1), self.page(member.x2, member.y2)
            beams.append(Beam("", x1, y1, x2, y2))
        for index, member in enumerate(members):
            self.place(member, index, beams, members)
        self.distractors(beams)

        # Shuffle IDs, so no method can lean on label and beam numbers lining up.
        beam_ids = [f"B{i + 1}" for i in range(len(beams))]
        self.rng.shuffle(beam_ids)
        for beam, beam_id in zip(beams, beam_ids, strict=True):
            beam.id = beam_id
        label_ids = [f"L{i + 1}" for i in range(len(self.labels))]
        self.rng.shuffle(label_ids)
        answers = {}
        for (label, index), label_id in zip(self.labels, label_ids, strict=True):
            label.id = label_id
            answers[label_id] = beams[index].id if index is not None else None
        order = sorted(range(len(self.labels)), key=lambda i: int(self.labels[i][0].id[1:]))
        beams_sorted = sorted(beams, key=lambda b: int(b.id[1:]))
        sheet = Sheet(
            sheet_id=sheet_id,
            labels=[self.labels[i][0] for i in order],
            beams=beams_sorted,
            lines=self.lines,
            meta={
                "style": self.style,
                "seed": self.seed,
                "points_per_foot": self.scale,
                "text_size": round(self.text, 2),
            },
        )
        return sheet, answers


def generate(
    out: Path, divide: int = 1, mixed_sides: float = 0.0, splits: list[str] | None = None
) -> None:
    for split, (styles, per_style, base) in SPLITS.items():
        if splits and split not in splits:
            continue
        count = 0
        for s, style in enumerate(styles):
            for i in range(max(per_style // divide, 1)):
                seed = base + s * 10_000 + i
                builder = Builder(style, seed, mixed_sides)
                sheet, answers = builder.build(f"{split}_{style}_{i:04d}")
                save(sheet, answers, out / split / "sheets", out / split / "answers")
                count += 1
        print(f"{split}: {count} sheets")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=HERE / "data" / "synthetic")
    parser.add_argument("--divide", type=int, default=1, help="make 1/N of the sheets, for tests")
    parser.add_argument("--mixed-sides", type=float, default=0.0, help="post-hoc v2 only")
    parser.add_argument("--splits", nargs="*", help="only these splits")
    args = parser.parse_args()
    generate(args.out, args.divide, args.mixed_sides, args.splits)


if __name__ == "__main__":
    main()
