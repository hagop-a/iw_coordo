"""Draw the steel design drawings and the fabricator's shop drawings for the sample project.

Standard library only. A minimal PDF writer emits Helvetica text and vector lines, like a PDF
exported from CAD, so the text layer and geometry can be read back exactly.

Two documents are written to sample_data/documents/:

- The structural design set from Keystone Structural Engineers: one framing plan per level, 4 to
  6. Each member is labeled with its size, and with its camber and top of steel (TOS) elevation
  where they differ from the general notes.
- Submittal S-03 from Ironbridge Steel Fabricators: one erection plan per level. Each member is
  labeled only with a piece mark, and a bill of materials on the same sheet lists each mark's
  size, length, camber and TOS elevation.

The differences between the two are seeded in shop_members(). The conflicts they should produce
are listed by hand in backend/eval/expected_drawing_conflicts.json, not derived from this file.

ASSUMPTION: horizontal framing only for now. Columns, connections and member lengths are drawn
but not part of the comparison.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

DOCUMENTS = Path(__file__).resolve().parent / "documents"

PROJECT = "CEDAR POINT OFFICE BUILDING"
ENGINEER = "KEYSTONE STRUCTURAL ENGINEERS"
FABRICATOR = "IRONBRIDGE STEEL FABRICATORS"

# Grid line positions in feet. Letters run east-west, numbers north-south.
GRID_X = {"A": 0, "B": 30, "C": 60, "D": 90, "E": 120}
GRID_Y = {"1": 0, "2": 30, "3": 60, "4": 90}

# Default top of steel for each level, in inches: 13 ft floor to floor, steel 4 1/2 in below floor.
LEVEL_TOS = {"4": 463.5, "5": 619.5, "6": 775.5}
DESIGN_SHEETS = {"4": "S-104", "5": "S-105", "6": "S-106"}
SHOP_SHEETS = {"4": "E-4", "5": "E-5", "6": "E-6"}

# Page: ARCH D, 36 x 24 in, landscape. Plan scale 1/8 in = 1 ft, so 9 points per foot.
PAGE_W, PAGE_H = 2592, 1728
SCALE = 9
ORIGIN = (300, 420)


@dataclass(frozen=True)
class Member:
    kind: str  # "G" girder on a column line, "B" beam
    x1: float
    y1: float
    x2: float
    y2: float
    size: str
    camber: str | None = None  # inches, as a fraction string such as "3/4"
    tos: float | None = None  # inches; None means the level's default from the general notes

    @property
    def location(self) -> str:
        return location_name(self)


def x_label(x: float) -> str:
    for name, position in GRID_X.items():
        if position == x:
            return name
    base = max((name for name, position in GRID_X.items() if position < x), key=GRID_X.get)
    return f"{base}+{x - GRID_X[base]:g}'"


def y_label(y: float) -> str:
    return next(name for name, position in GRID_Y.items() if position == y)


def location_name(member: Member) -> str:
    """Grid location such as "2/B-C" for a member on line 2, or "B+15'/2-3" for an infill beam."""
    if member.x1 == member.x2:
        return f"{x_label(member.x1)}/{y_label(member.y1)}-{y_label(member.y2)}"
    return f"{y_label(member.y1)}/{x_label(member.x1)}-{x_label(member.x2)}"


def feet_inches(inches: float) -> str:
    """Format inches as 38'-7 1/2", to the nearest eighth."""
    eighths = round(inches * 8)
    feet, eighths = divmod(eighths, 96)
    whole, eighths = divmod(eighths, 8)
    if eighths == 0:
        return f"{feet}'-{whole}\""
    numerator, denominator = eighths, 8
    while numerator % 2 == 0:
        numerator, denominator = numerator // 2, denominator // 2
    return f"{feet}'-{whole} {numerator}/{denominator}\""


# ---------------------------------------------------------------------------------------------
# Framing


def design_members(level: str) -> list[Member]:
    members = []
    letters = list(GRID_X)
    numbers = list(GRID_Y)
    for number in numbers:
        edge = number in (numbers[0], numbers[-1])
        for start, end in pairwise(letters):
            y = GRID_Y[number]
            if edge:
                members.append(Member("G", GRID_X[start], y, GRID_X[end], y, "W21x44"))
            else:
                members.append(Member("G", GRID_X[start], y, GRID_X[end], y, "W24x55", "3/4"))
    for letter in letters:
        edge = letter in (letters[0], letters[-1])
        for start, end in pairwise(numbers):
            x = GRID_X[letter]
            if edge:
                members.append(Member("B", x, GRID_Y[start], x, GRID_Y[end], "W16x26"))
            else:
                members.append(Member("B", x, GRID_Y[start], x, GRID_Y[end], "W18x35", "1/2"))
    for left, right in pairwise(letters):
        x = (GRID_X[left] + GRID_X[right]) / 2
        for start, end in pairwise(numbers):
            members.append(Member("B", x, GRID_Y[start], x, GRID_Y[end], "W16x31", "1/2"))

    if level == "4":
        # Depressed slab for the level 4 shower rooms: the infill in bay A-B/1-2 sits 1 1/2 in
        # lower than the rest of the floor, noted on the plan rather than in the general notes.
        members = [
            replace(member, tos=462.0) if member.location == "A+15'/1-2" else member
            for member in members
        ]
    return members


def shop_members(level: str) -> list[Member]:
    """The fabricator's members, with the seeded differences from the design."""
    members = design_members(level)

    def change(location: str, **fields) -> None:
        index = next(i for i, member in enumerate(members) if member.location == location)
        members[index] = replace(members[index], **fields)

    if level == "4":
        # Seeded: an interior beam detailed one size too light.
        change("B/2-3", size="W16x26")
        # Seeded: camber left off an interior girder.
        change("3/C-D", camber=None)
        # Decoy: the depressed infill beam's TOS matches the design's local note.
    if level == "5":
        # Seeded: an infill beam left off the erection plan and the bill of materials.
        members = [member for member in members if member.location != "C+15'/3-4"]
        # Seeded: an extra beam from a superseded layout with a floor opening.
        members.append(Member("B", 10, 0, 10, 30, "W12x14"))
    if level == "6":
        # Seeded: a girder detailed heavier than designed. Heavier still needs the engineer's
        # approval, because it changes connection design and member weight.
        change("3/C-D", size="W24x62")
        # Seeded: TOS six inches low on an interior girder.
        change("2/B-C", tos=LEVEL_TOS["6"] - 6)
        # Seeded: an infill beam detailed 2 ft east of its design location.
        change("C+15'/2-3", x1=77, x2=77)
    return members


# ---------------------------------------------------------------------------------------------
# Minimal PDF writer


class Page:
    def __init__(self) -> None:
        self.ops: list[str] = []

    def line(self, x1, y1, x2, y2, width=1.0, dash: tuple[int, int] | None = None) -> None:
        pattern = f"[{dash[0]} {dash[1]}] 0 d" if dash else "[] 0 d"
        self.ops.append(f"{width:g} w {pattern} {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def rect(self, x, y, w, h, width=1.0) -> None:
        self.ops.append(f"{width:g} w [] 0 d {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")

    def circle(self, cx, cy, r, width=1.0) -> None:
        k = 0.5523 * r
        self.ops.append(
            f"{width:g} w [] 0 d {cx + r:.2f} {cy:.2f} m "
            f"{cx + r:.2f} {cy + k:.2f} {cx + k:.2f} {cy + r:.2f} {cx:.2f} {cy + r:.2f} c "
            f"{cx - k:.2f} {cy + r:.2f} {cx - r:.2f} {cy + k:.2f} {cx - r:.2f} {cy:.2f} c "
            f"{cx - r:.2f} {cy - k:.2f} {cx - k:.2f} {cy - r:.2f} {cx:.2f} {cy - r:.2f} c "
            f"{cx + k:.2f} {cy - r:.2f} {cx + r:.2f} {cy - k:.2f} {cx + r:.2f} {cy:.2f} c S"
        )

    def text(self, x, y, value: str, size=8.0, bold=False) -> None:
        escaped = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        font = "F2" if bold else "F1"
        self.ops.append(f"BT /{font} {size:g} Tf {x:.2f} {y:.2f} Td ({escaped}) Tj ET")

    def centered(self, x, y, value: str, size=8.0, bold=False) -> None:
        self.text(x - text_width(value, size) / 2, y, value, size, bold)


def text_width(value: str, size: float) -> float:
    # ASSUMPTION: an average Helvetica glyph is about 0.55 em wide. Close enough to center labels.
    return len(value) * size * 0.55


def write_pdf(path: Path, pages: list[Page], title: str) -> None:
    """Write pages as an uncompressed PDF with no timestamps, so the output is reproducible."""
    page_ids = [5 + 2 * index for index in range(len(pages))]
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects = {
        1: "<< /Type /Catalog /Pages 2 0 R >>",
        2: f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        3: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        4: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    }
    for page_id, page in zip(page_ids, pages, strict=True):
        stream = "\n".join(page.ops).encode("latin-1")
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {page_id + 1} 0 R >>"
        )
        objects[page_id + 1] = (
            f"<< /Length {len(stream)} >>\nstream\n" + stream.decode("latin-1") + "\nendstream"
        )
    info_id = max(objects) + 1
    objects[info_id] = f"<< /Title ({title}) /Producer (Coordo sample data generator) >>"

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(output)
        output += f"{object_id} 0 obj\n{objects[object_id]}\nendobj\n".encode("latin-1")
    xref = len(output)
    output += f"xref\n0 {info_id + 1}\n0000000000 65535 f \n".encode()
    for object_id in range(1, info_id + 1):
        output += f"{offsets[object_id]:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {info_id + 1} /Root 1 0 R /Info {info_id} 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    path.write_bytes(bytes(output))


# ---------------------------------------------------------------------------------------------
# Sheets


def to_page(x_ft: float, y_ft: float) -> tuple[float, float]:
    return ORIGIN[0] + x_ft * SCALE, ORIGIN[1] + y_ft * SCALE


def draw_grid(page: Page) -> None:
    top = to_page(0, max(GRID_Y.values()))[1]
    right = to_page(max(GRID_X.values()), 0)[0]
    for name, x in GRID_X.items():
        px = to_page(x, 0)[0]
        page.line(px, ORIGIN[1] - 40, px, top + 40, width=0.5, dash=(18, 6))
        page.circle(px, top + 64, 18)
        page.centered(px, top + 59, name, size=14, bold=True)
    for name, y in GRID_Y.items():
        py = to_page(0, y)[1]
        page.line(ORIGIN[0] - 40, py, right + 40, py, width=0.5, dash=(18, 6))
        page.circle(ORIGIN[0] - 64, py, 18)
        page.centered(ORIGIN[0] - 64, py - 5, name, size=14, bold=True)
    for x in GRID_X.values():
        for y in GRID_Y.values():
            px, py = to_page(x, y)
            page.rect(px - 6, py - 6, 12, 12, width=1.5)


def draw_member(page: Page, member: Member, labels: list[str]) -> None:
    x1, y1 = to_page(member.x1, member.y1)
    x2, y2 = to_page(member.x2, member.y2)
    page.line(x1, y1, x2, y2, width=2.5 if member.kind == "G" else 1.5)
    for index, label in enumerate(labels):
        if member.y1 == member.y2:
            # Quarter point, clear of the infill beams that frame in at midspan.
            quarter_x = x1 + (x2 - x1) / 4
            page.centered(quarter_x, y1 + 6 + 10 * (len(labels) - 1 - index), label)
        else:
            page.text(x1 + 6, (y1 + y2) / 2 - 3 - 10 * index, label)


def draw_title_block(page: Page, lines: list[tuple[str, float, bool]], sheet: str) -> None:
    page.rect(36, 36, PAGE_W - 72, PAGE_H - 72, width=2)
    left = PAGE_W - 470
    page.rect(left, 36, 434, 300, width=1.5)
    y = 300
    for value, size, bold in lines:
        page.text(left + 18, y, value, size=size, bold=bold)
        y -= size + 12
    page.text(left + 18, 60, "SHEET", size=10)
    page.text(left + 120, 54, sheet, size=28, bold=True)


def design_sheet(level: str) -> Page:
    page = Page()
    draw_grid(page)
    default = feet_inches(LEVEL_TOS[level])
    for member in design_members(level):
        labels = [member.size + (f' c={member.camber}"' if member.camber else "")]
        if member.tos is not None:
            labels.append(f"TOS {feet_inches(member.tos)}")
        draw_member(page, member, labels)
    page.text(ORIGIN[0], 1420, f"LEVEL {level} FRAMING PLAN", size=20, bold=True)
    page.text(ORIGIN[0], 1396, 'SCALE: 1/8" = 1\'-0"', size=10)
    notes = [
        "GENERAL NOTES",
        f"1. TOP OF STEEL (TOS) EL. {default} UNLESS NOTED OTHERWISE.",
        "2. c= INDICATES CAMBER IN INCHES. NO CAMBER WHERE NOT SHOWN.",
        "3. ALL WIDE FLANGE MEMBERS ASTM A992.",
        "4. ALL BEAM CONNECTIONS SHALL BE DESIGNED BY THE FABRICATOR'S ENGINEER.",
    ]
    for index, note in enumerate(notes):
        page.text(1560, 1300 - 18 * index, note, size=10, bold=index == 0)
    draw_title_block(
        page,
        [
            (PROJECT, 14, True),
            (ENGINEER, 11, False),
            (f"LEVEL {level} FRAMING PLAN", 12, True),
            ("ISSUED FOR CONSTRUCTION 2026-06-15", 10, False),
        ],
        DESIGN_SHEETS[level],
    )
    return page


def shop_sheet(level: str) -> Page:
    page = Page()
    draw_grid(page)
    members = sorted(shop_members(level), key=lambda m: (m.kind, m.y1, m.x1))
    counters = {"G": 0, "B": 0}
    rows = []
    for member in members:
        counters[member.kind] += 1
        mark = f"{level}{member.kind}{counters[member.kind]}"
        draw_member(page, member, [mark])
        span_ft = abs(member.x2 - member.x1) + abs(member.y2 - member.y1)
        # ASSUMPTION: cut length is the grid span less 1/2 in at each end for connection clearance.
        length = feet_inches(span_ft * 12 - 1)
        tos = feet_inches(member.tos if member.tos is not None else LEVEL_TOS[level])
        # Decoy: the fabricator writes sizes in capitals (W18X35), which is the same section.
        camber = f'{member.camber}"' if member.camber else "-"
        rows.append((mark, member.size.upper(), length, camber, tos, "1"))

    page.text(ORIGIN[0], 1420, f"ERECTION PLAN - LEVEL {level}", size=20, bold=True)
    page.text(ORIGIN[0], 1396, 'SCALE: 1/8" = 1\'-0"', size=10)
    page.text(
        ORIGIN[0], 1376, "PIECE MARKS SHOWN ON PLAN. SEE BILL OF MATERIALS FOR SIZES.", size=10
    )

    columns = [
        ("MARK", 0),
        ("SIZE", 70),
        ("LENGTH", 160),
        ("CAMBER", 250),
        ("TOS EL.", 330),
        ("QTY", 430),
    ]
    left, top, row_height = 1600, 1600, 15
    page.text(left, top + 24, "BILL OF MATERIALS", size=12, bold=True)
    for name, offset in columns:
        page.text(left + offset, top + 4, name, size=9, bold=True)
    page.line(left - 6, top + 18, left + 470, top + 18)
    page.line(left - 6, top, left + 470, top)
    for index, row in enumerate(rows):
        y = top - row_height * (index + 1)
        for (_, offset), value in zip(columns, row, strict=True):
            page.text(left + offset, y + 4, value, size=9)
        page.line(left - 6, y, left + 470, y, width=0.3)
    draw_title_block(
        page,
        [
            (PROJECT, 14, True),
            (FABRICATOR, 11, False),
            ("SUBMITTAL S-03: STRUCTURAL STEEL L4-L6", 11, True),
            (f"ERECTION PLAN - LEVEL {level}", 12, True),
            ("SUBMITTED FOR APPROVAL 2026-11-10", 10, False),
        ],
        SHOP_SHEETS[level],
    )
    return page


def write_drawings() -> list[Path]:
    DOCUMENTS.mkdir(exist_ok=True)
    design = DOCUMENTS / "structural_framing_plans_S-104_to_S-106.pdf"
    shop = DOCUMENTS / "S-03_steel_shop_drawings_L4-L6.pdf"
    write_pdf(design, [design_sheet(level) for level in LEVEL_TOS], "Structural framing plans")
    write_pdf(shop, [shop_sheet(level) for level in LEVEL_TOS], "S-03 Structural steel L4-L6")
    return [design, shop]


if __name__ == "__main__":
    for path in write_drawings():
        print(path)
