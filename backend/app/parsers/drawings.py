"""Read steel framing members from vector PDF plans: design framing plans and shop erection plans.

Everything here is deterministic. Code reads the PDF's text layer and vector lines, so a member's
size, camber and elevation are exactly what the drawing says, and its position comes from the
drawn geometry measured against the grid. No AI is involved.

ASSUMPTION: plans are vector PDFs exported from CAD, with a text layer. A scanned plan has no text
layer and is reported as unreadable rather than guessed at.
ASSUMPTION: a member is drawn as one solid straight line at least MEMBER_MIN_LINEWIDTH points
wide. Grid lines are dashed or thinner.
ASSUMPTION: grid bubbles are circles with the grid name inside, on the extension of the grid line.
ASSUMPTION: each plan states its scale in a note such as SCALE: 1/8" = 1'-0", or in a title block
field labeled SCALE with the value on the line below.
ASSUMPTION: a page is a framing plan only if its title names a framing or erection plan. Other
plans drawn on the same grid (architectural, MEP, anchor bolt, deck layout) are not read.
ASSUMPTION: a label belongs to the nearest member within LABEL_MAX_GAP points of it. Text written
vertically runs along its member, so it can only label a member drawn vertically. Horizontal text
can label either, because vertical members are often labeled with horizontal text beside them.
ASSUMPTION: floors named by ordinal ("SECOND FLOOR FRAMING PLAN") are the numbered levels, so a
design plan titled that way pairs with shop plans titled "LEVEL 2".
ASSUMPTION: where sizes are labeled on the plan, a member with no camber label has no camber, as
the sample general notes state. Projects whose notes say otherwise need this revisited.
"""

import io
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace

import pdfplumber

from app.domain.enums import DrawingRole
from app.domain.records import (
    BBox,
    DrawingMemberRecord,
    DrawingSheetRecord,
    GridCoordinate,
)
from app.domain.units import find_section, normalize_section, parse_length
from app.parsers.errors import ParseResult, RowError

MEMBER_MIN_LINEWIDTH = 1.2
LABEL_MAX_GAP = 20.0
# Offsets are rounded to the inch, and anything within 3 inches of a grid line is on it.
SNAP_FT = 0.25
BUBBLE_MIN, BUBBLE_MAX = 16.0, 72.0
MIN_MEMBER_FT = 1.0

GRID_NAME = re.compile(r"^(?:[A-Z]{1,2}|\d{1,2})(?:\.\d)?$")
# Design sheets such as S-104, and fabricator sheets numbered by spec section such as 0512-005.
SHEET_NUMBER = re.compile(r"^(?:[A-Z]{1,3}-?\d{1,4}(?:\.\d{1,2})?|\d{2,4}-\d{2,4})$")
# Piece marks such as 4B12, G205 or B3X1.
MARK = re.compile(r"^\d*[A-Z]{1,3}\d+(?:[A-Z]\d*)?$")
ELEVATION = r"-?\d+'(?:\s*-?\s*\d+(?:\s+\d+/\d+)?\")?"
SCALE_VALUE = r"(?P<paper>\d+\s+\d+/\d+|\d+/\d+|\d+)\s*\"\s*=\s*1\s*'\s*-?\s*0"
SCALE = re.compile(rf"SCALE\s*:?\s*{SCALE_VALUE}")
SCALE_FIELD = re.compile(rf"^{SCALE_VALUE}")
ORDINALS = ("FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH")
LEVEL = re.compile(
    r"\bLEVEL\s+(?P<level>\d{1,3}|[A-Z]{1,2}\d?)\b|\b(?P<roof>ROOF)\s+FRAMING\b"
    rf"|\b(?P<ordinal>{'|'.join(ORDINALS)})\s+FLOOR\b"
)
FRAMING_TITLE = re.compile(r"\b(?:FRAMING|ERECTION)\b")
# Submittal numbers such as S-03, or a spec section and sequence such as 051200-01.
SUBMITTAL_ID = r"(?P<id>\d{6}-\d{2}|[A-Z]{1,3}-?\d{1,4})\b(?:\s+(?i:rev)\.?\s*(?P<rev>\d+))?"
SUBMITTAL = re.compile(rf"\bSUBMITTAL\s+(?:NO\.?\s*)?{SUBMITTAL_ID}")
SUBMITTAL_FIELD = re.compile(rf"^{SUBMITTAL_ID}")
DEFAULT_TOS = re.compile(
    rf"(?:TOP OF STEEL|\bTOS\b|\bT\.O\.S\.).*?\bEL(?:EV)?\.?\s*=?\s*(?P<value>{ELEVATION})\s*"
    r"(?:UNLESS NOTED OTHERWISE|U\.?N\.?O\.?)"
)
LABEL_TOS = re.compile(rf"\bT\.?O\.?S\.?\s*(?:EL\.?)?\s*=?\s*(?P<value>{ELEVATION})")
LABEL_CAMBER = re.compile(r"\b[cC]\s*=\s*(?P<value>\d+(?:\s+\d+/\d+|/\d+|\.\d+)?)\s*\"?")
NO_CAMBER = {"-", "—", "NONE", "0", '0"'}

BOM_FIELDS = (
    ("mark", ("MARK",)),
    ("size", ("SIZE", "SECTION", "SHAPE", "MEMBER")),
    ("camber", ("CAMBER",)),
    ("tos", ("TOS", "TOP OF STEEL", "ELEV")),
    ("qty", ("QTY", "QUANTITY")),
    ("length", ("LENGTH",)),
)


@dataclass(frozen=True)
class DrawingFile:
    role: DrawingRole
    filename: str
    content: bytes


@dataclass
class DrawingParseResult(ParseResult[DrawingMemberRecord]):
    sheets: list[DrawingSheetRecord] = field(default_factory=list)
    # Pages that are not framing plans. Reported only when the file has no framing plan at all,
    # because a drawing set is mostly other sheets.
    skipped_pages: list[RowError] = field(default_factory=list)


@dataclass(frozen=True)
class TextLine:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    vertical: bool = False

    @property
    def bbox(self) -> BBox:
        return (self.x0, self.top, self.x1, self.bottom)


@dataclass(frozen=True)
class Segment:
    x0: float
    top: float
    x1: float
    bottom: float

    @property
    def vertical(self) -> bool:
        return abs(self.x1 - self.x0) < abs(self.bottom - self.top)

    def distance_to(self, line: TextLine) -> float:
        dx = max(line.x0 - self.x1, 0.0, self.x0 - line.x1)
        dy = max(line.top - self.bottom, 0.0, self.top - line.bottom)
        return math.hypot(dx, dy)


@dataclass(frozen=True)
class Grid:
    # (name, position) sorted along each axis. x is from the left edge; y is up from the bottom.
    x: list[tuple[str, float]]
    y: list[tuple[str, float]]
    page_height: float

    def plan_area(self, margin: float) -> BBox:
        xs = [position for _, position in self.x]
        tops = [self.page_height - position for _, position in self.y]
        return (min(xs) - margin, min(tops) - margin, max(xs) + margin, max(tops) + margin)


@dataclass
class BomRow:
    mark: str
    size: str | None
    camber_in: float | None
    tos_in: float | None
    qty: int
    bbox: BBox


@dataclass
class PageContext:
    file: DrawingFile
    page: int
    sheet: str
    result: DrawingParseResult

    def warn(self, message: str) -> None:
        self.result.warnings.append(RowError(self.file.filename, 0, None, message, page=self.page))

    def fail(self, message: str) -> None:
        self.result.errors.append(RowError(self.file.filename, 0, None, message, page=self.page))

    def skip(self, message: str) -> None:
        row = RowError(self.file.filename, 0, None, message, page=self.page)
        self.result.skipped_pages.append(row)


def parse_drawing_pdf(file: DrawingFile, label_matcher: str | None = None) -> DrawingParseResult:
    """Read every framing plan in a PDF. `label_matcher` is "rule" or "model"; None uses the
    LABEL_MATCHER setting."""
    if label_matcher is None:
        from app.core.config import get_settings

        label_matcher = get_settings().label_matcher
    result = DrawingParseResult()
    try:
        pdf = pdfplumber.open(io.BytesIO(file.content))
    except Exception as error:  # pdfminer raises several unrelated types for unreadable files.
        result.errors.append(RowError(file.filename, 0, None, f"not a readable PDF ({error})"))
        return result
    with pdf:
        for number, page in enumerate(pdf.pages, start=1):
            _read_page(page, number, file, result, label_matcher)
    if not result.sheets and not result.errors:
        # A drawing set is mostly other trades' sheets, so this is a note, not a failure. The
        # reasons are counted so a steel set that should have been read can be diagnosed.
        reasons = Counter(row.message.split(",")[0] for row in result.skipped_pages)
        summary = "; ".join(
            f"{count} page{'s' * (count != 1)}: {reason}" for reason, count in reasons.items()
        )
        message = "no framing or erection plan found, so the file was not checked"
        result.warnings.append(
            RowError(file.filename, 0, None, f"{message} ({summary})" if summary else message)
        )
    return result


def _read_page(
    page, number: int, file: DrawingFile, result: DrawingParseResult, label_matcher: str = "rule"
) -> None:
    # Rotated text comes back a character at a time; it is rebuilt by _vertical_lines.
    words = [w for w in page.extract_words(extra_attrs=["size", "upright"]) if w["upright"]]
    context = PageContext(file, number, f"page {number}", result)
    if not words:
        context.warn("no text layer, so the page was not read (scanned drawings are not supported)")
        return
    lines = _text_lines(words)
    grid = _find_grid(page, words)
    if grid is None:
        context.skip("no grid lines with grid bubbles found, so the page was not read as a plan")
        return
    if not any(FRAMING_TITLE.search(line.text) for line in lines):
        context.skip("not titled as a framing or erection plan, so the page was not read")
        return
    lines += _vertical_lines(page.chars)
    context.sheet = _find_sheet_number(words) or context.sheet
    points_per_foot = _find_scale(lines)
    if points_per_foot is None:
        context.fail('no drawing scale found; expected a note such as SCALE: 1/8" = 1\'-0"')
        return
    level = _find_level(lines)
    submittal_id, revision = _find_submittal(lines)
    default_tos = _first_match(DEFAULT_TOS, lines, "value")
    default_tos_in = parse_length(default_tos) if default_tos else None

    bom = _find_bill_of_materials(words, context)
    area = grid.plan_area(LABEL_MAX_GAP)
    labels = [line for line in lines if _overlaps(line.bbox, area)]
    segments = _member_segments(page, grid, points_per_foot, context)
    if label_matcher == "model":
        assigned = _assign_labels_by_model(page, labels, segments, set(bom), context)
    else:
        assigned = _assign_labels(labels, segments, set(bom), context)

    members = []
    for segment in segments:
        record = _build_member(
            segment,
            assigned.get(segment, []),
            grid,
            points_per_foot,
            bom,
            default_tos_in,
            level,
            submittal_id,
            context,
        )
        if record is not None:
            members.append(record)

    if members and level is None:
        context.fail("no level found in the sheet title, such as LEVEL 4 FRAMING PLAN")
        return
    _check_bom_usage(bom, members, context)
    members = _unique_ids(members)
    result.records.extend(members)
    result.sheets.append(
        DrawingSheetRecord(
            document=file.filename,
            page=number,
            sheet=context.sheet,
            role=file.role,
            level=level,
            submittal_id=submittal_id,
            member_count=len(members),
            revision=revision,
        )
    )


# ---------------------------------------------------------------------------------------------
# Text


def _text_lines(words: list[dict]) -> list[TextLine]:
    """Join words that share a baseline and sit within about two spaces of each other."""
    lines: list[list[dict]] = []
    for word in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        current = lines[-1] if lines else None
        if (
            current
            and abs(word["top"] - current[-1]["top"]) <= 1.0
            and word["x0"] - current[-1]["x1"] <= 0.6 * max(word["size"], current[-1]["size"])
        ):
            current.append(word)
        else:
            lines.append([word])
    return [
        TextLine(
            text=" ".join(word["text"] for word in group),
            x0=min(word["x0"] for word in group),
            x1=max(word["x1"] for word in group),
            top=min(word["top"] for word in group),
            bottom=max(word["bottom"] for word in group),
            size=max(word["size"] for word in group),
        )
        for group in lines
    ]


def _vertical_lines(chars: list[dict]) -> list[TextLine]:
    """Rebuild text written up or down the page, which pdfplumber returns a character at a time."""
    columns: dict[tuple[int, bool], list[dict]] = defaultdict(list)
    for char in chars:
        if not char.get("upright", True):
            # The text matrix's second entry is positive for text that reads bottom to top.
            columns[(round(char["x0"]), char["matrix"][1] > 0)].append(char)
    lines = []
    for (_, upward), column in columns.items():
        column.sort(key=lambda char: -char["bottom"] if upward else char["top"])
        group: list[dict] = []
        for char in [*column, None]:
            if group and (char is None or _char_gap(group[-1], char, upward) > 0.5 * char["size"]):
                text = "".join(member["text"] for member in group).strip()
                if text:
                    lines.append(
                        TextLine(
                            text=text,
                            x0=min(member["x0"] for member in group),
                            x1=max(member["x1"] for member in group),
                            top=min(member["top"] for member in group),
                            bottom=max(member["bottom"] for member in group),
                            size=max(member["size"] for member in group),
                            vertical=True,
                        )
                    )
                group = []
            if char is not None:
                group.append(char)
    return lines


def _char_gap(previous: dict, char: dict, upward: bool) -> float:
    return previous["top"] - char["bottom"] if upward else char["top"] - previous["bottom"]


def _first_match(pattern: re.Pattern, lines: list[TextLine], group: str) -> str | None:
    for line in lines:
        match = pattern.search(line.text)
        if match and match.group(group):
            return match.group(group)
    return None


def _field_below(label: str, lines: list[TextLine]) -> TextLine | None:
    """A title block value written on the line just below its label, such as SCALE."""
    heading_pattern = re.compile(rf"^{label}\b")
    for heading in lines:
        if heading.vertical or not heading_pattern.match(heading.text):
            continue
        below = [
            line
            for line in lines
            if not line.vertical
            and 0 <= line.top - heading.bottom <= 2 * heading.size
            and abs(line.x0 - heading.x0) <= 2 * heading.size
        ]
        if below:
            return min(below, key=lambda line: line.top)
    return None


def _find_scale(lines: list[TextLine]) -> float | None:
    paper = _first_match(SCALE, lines, "paper")
    if paper is None and (field := _field_below("SCALE", lines)):
        match = SCALE_FIELD.match(field.text)
        paper = match["paper"] if match else None
    paper_inches = parse_length(paper + '"') if paper else None
    return paper_inches * 72 if paper_inches else None


def _find_submittal(lines: list[TextLine]) -> tuple[str | None, int | None]:
    """The submittal number and revision from the title block."""
    match = next((m for line in lines if (m := SUBMITTAL.search(line.text))), None)
    if match is None and (field := _field_below("SUBMITTAL", lines)):
        match = SUBMITTAL_FIELD.match(field.text)
    if match is None:
        return None, None
    return match["id"], int(match["rev"]) if match["rev"] else None


def _find_level(lines: list[TextLine]) -> str | None:
    """The level named in the largest title on the sheet."""
    for line in sorted(lines, key=lambda line: -line.size):
        match = LEVEL.search(line.text)
        if match:
            if match["ordinal"]:
                return str(ORDINALS.index(match["ordinal"]) + 1)
            return match["level"] or match["roof"]
    return None


def _find_sheet_number(words: list[dict]) -> str | None:
    """The sheet number is the largest text on the sheet that looks like S-104 or E-4."""
    candidates = [word for word in words if SHEET_NUMBER.match(word["text"])]
    if not candidates:
        return None
    return max(candidates, key=lambda word: (word["size"], word["top"]))["text"]


# ---------------------------------------------------------------------------------------------
# Geometry


def _is_member_line(line: dict) -> bool:
    dash = line.get("dash")
    dashed = bool(dash and dash[0])
    return not dashed and (line.get("linewidth") or 0) >= MEMBER_MIN_LINEWIDTH


def _find_grid(page, words: list[dict]) -> Grid | None:
    guides = [line for line in page.lines if not _is_member_line(line)]
    x_grids: dict[str, float] = {}
    y_grids: dict[str, float] = {}
    for curve in page.curves:
        width, height = curve["x1"] - curve["x0"], curve["bottom"] - curve["top"]
        if not (BUBBLE_MIN <= width <= BUBBLE_MAX and abs(width - height) <= 2):
            continue
        inside = [
            word
            for word in words
            if word["x0"] >= curve["x0"]
            and word["x1"] <= curve["x1"]
            and word["top"] >= curve["top"]
            and word["bottom"] <= curve["bottom"]
        ]
        if len(inside) != 1 or not GRID_NAME.match(inside[0]["text"]):
            continue
        name = inside[0]["text"]
        cx, cy = (curve["x0"] + curve["x1"]) / 2, (curve["top"] + curve["bottom"]) / 2
        if any(abs(g["x0"] - g["x1"]) < 0.5 and abs(g["x0"] - cx) <= 1.5 for g in guides):
            x_grids[name] = cx
        elif any(abs(g["top"] - g["bottom"]) < 0.5 and abs(g["top"] - cy) <= 1.5 for g in guides):
            y_grids[name] = page.height - cy
    if len(x_grids) < 2 or len(y_grids) < 2:
        return None
    return Grid(
        x=sorted(x_grids.items(), key=lambda item: item[1]),
        y=sorted(y_grids.items(), key=lambda item: item[1]),
        page_height=page.height,
    )


def _coordinate(
    grids: list[tuple[str, float]], position: float, points_per_foot: float
) -> GridCoordinate:
    """Name a position by the grid line at or before it, plus an offset in feet past it."""
    base_name, base_position = grids[0]
    for name, grid_position in grids:
        if grid_position <= position + SNAP_FT * points_per_foot:
            base_name, base_position = name, grid_position
    offset_ft = round((position - base_position) / points_per_foot * 12) / 12
    if abs(offset_ft) <= SNAP_FT:
        offset_ft = 0.0
    return GridCoordinate(base_name, offset_ft)


def _inside(box: BBox, area: BBox) -> bool:
    return box[0] >= area[0] and box[2] <= area[2] and box[1] >= area[1] and box[3] <= area[3]


def _overlaps(box: BBox, area: BBox) -> bool:
    return box[0] <= area[2] and box[2] >= area[0] and box[1] <= area[3] and box[3] >= area[1]


def _member_segments(page, grid: Grid, points_per_foot: float, context) -> list[Segment]:
    area = grid.plan_area(SNAP_FT * points_per_foot + 1)
    segments, diagonals = [], 0
    for line in page.lines:
        if not _is_member_line(line):
            continue
        segment = Segment(line["x0"], line["top"], line["x1"], line["bottom"])
        if not _inside((segment.x0, segment.top, segment.x1, segment.bottom), area):
            continue
        length = max(segment.x1 - segment.x0, segment.bottom - segment.top)
        if length < MIN_MEMBER_FT * points_per_foot:
            continue
        if min(segment.x1 - segment.x0, segment.bottom - segment.top) > 0.5:
            diagonals += 1
            continue
        segments.append(segment)
    if diagonals:
        context.warn(f"{diagonals} diagonal members were skipped; only straight runs are read")
    return segments


# ---------------------------------------------------------------------------------------------
# Labels and the bill of materials


@dataclass(frozen=True)
class LabelFacts:
    line: TextLine
    size: str | None = None
    camber_in: float | None = None
    tos_in: float | None = None
    marks: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not (
            self.size or self.camber_in is not None or self.tos_in is not None or self.marks
        )


def _label_facts(line: TextLine, bom_marks: set[str]) -> LabelFacts:
    camber = LABEL_CAMBER.search(line.text)
    tos = LABEL_TOS.search(line.text)
    size = find_section(line.text)
    tokens = [token.strip(",;") for token in line.text.split()]
    # A token is a piece mark if the bill of materials lists it, or if it is shaped like one, so
    # a mark missing from the bill of materials is still noticed.
    marks = tuple(
        token
        for token in tokens
        if token in bom_marks or (MARK.match(token) and not normalize_section(token))
    )
    return LabelFacts(
        line=line,
        size=size,
        camber_in=parse_length(camber["value"] + '"') if camber else None,
        tos_in=parse_length(tos["value"]) if tos else None,
        marks=marks,
    )


def _assign_labels(
    labels: list[TextLine], segments: list[Segment], bom_marks: set[str], context: PageContext
) -> dict[Segment, list[LabelFacts]]:
    assigned: dict[Segment, list[LabelFacts]] = {}
    for line in labels:
        facts = _label_facts(line, bom_marks)
        candidates = [s for s in segments if s.vertical] if line.vertical else segments
        if facts.empty or not candidates:
            continue
        ranked = sorted(candidates, key=lambda segment: segment.distance_to(line))
        nearest = ranked[0].distance_to(line)
        if nearest > LABEL_MAX_GAP:
            context.warn(f"label '{line.text}' is not next to any member, so it was ignored")
            continue
        if len(ranked) > 1 and ranked[1].distance_to(line) - nearest < 1.0:
            context.warn(f"label '{line.text}' is equally close to two members, so it was ignored")
            continue
        assigned.setdefault(ranked[0], []).append(facts)
    return assigned


def _label_model():
    """The trained label matcher, loaded once. None, with the reason, when it cannot load."""
    global _LABEL_MODEL
    if _LABEL_MODEL is None:
        from pathlib import Path

        from app.core.config import get_settings

        path = get_settings().label_model_path or str(
            Path(__file__).resolve().parents[2]
            / "research"
            / "label_matching"
            / "models"
            / "label_model_v1.pkl"
        )
        try:
            from app.matching.model import LabelModel

            _LABEL_MODEL = (LabelModel.load(Path(path)), None)
        except Exception as error:  # missing file, missing ml extra, or an unreadable pickle
            _LABEL_MODEL = (None, f"label model could not be loaded ({error})")
    return _LABEL_MODEL


_LABEL_MODEL = None


def _assign_labels_by_model(
    page, labels: list[TextLine], segments: list[Segment], bom_marks: set[str], context
) -> dict[Segment, list[LabelFacts]]:
    """Give labels to members with the trained matcher. A match scoring below the model's
    confidence cutoff is not used: the label is reported as needing review instead of guessed.
    If the model cannot load, the nearest-member rule is used and a warning says so."""
    model, problem = _label_model()
    if model is None:
        context.warn(f"{problem}; labels were matched by the nearest-member rule")
        return _assign_labels(labels, segments, bom_marks, context)
    from app.matching.sheet import Beam, Label, Line, Sheet

    facts = {f"L{i}": _label_facts(line, bom_marks) for i, line in enumerate(labels)}
    sheet_labels = [
        Label(f"L{i}", line.text, line.bbox, line.size, 90.0 if line.vertical else 0.0)
        for i, line in enumerate(labels)
    ]
    by_id = {f"B{i}": segment for i, segment in enumerate(segments)}
    beams = [Beam(key, s.x0, s.top, s.x1, s.bottom) for key, s in by_id.items()]
    thin = [
        Line(line["x0"], line["top"], line["x1"], line["bottom"])
        for line in page.lines
        if not _is_member_line(line)
    ]
    include = {key for key, value in facts.items() if not value.empty}
    sheet = Sheet(context.sheet, sheet_labels, beams, thin)
    matches, confidence = model.match(sheet, include=include)
    assigned: dict[Segment, list[LabelFacts]] = {}
    for key in include:
        beam = matches.get(key)
        text = facts[key].line.text
        if beam is None:
            context.warn(f"label '{text}' is not next to any member, so it was ignored")
        elif confidence.get(key, 0.0) < model.confidence_cutoff:
            context.warn(f"label '{text}' needs review: no member matched it with confidence")
        else:
            assigned.setdefault(by_id[beam], []).append(facts[key])
    return assigned


def _bom_field(header: str) -> str | None:
    for name, keywords in BOM_FIELDS:
        if any(keyword in header for keyword in keywords):
            return name
    return None


def _cells(words: list[dict], gap: float) -> list[list[dict]]:
    cells: list[list[dict]] = []
    for word in sorted(words, key=lambda w: w["x0"]):
        if cells and word["x0"] - cells[-1][-1]["x1"] <= gap:
            cells[-1].append(word)
        else:
            cells.append([word])
    return cells


def _find_bill_of_materials(words: list[dict], context: PageContext) -> dict[str, BomRow]:
    """Read a table whose header row has MARK and SIZE columns, one row per piece mark."""
    rows: dict[str, BomRow] = {}
    for mark_word in (word for word in words if word["text"].upper() == "MARK"):
        header_words = [w for w in words if abs(w["top"] - mark_word["top"]) <= 1.5]
        header_words = [w for w in header_words if w["x0"] >= mark_word["x0"] - 1]
        header = _cells(header_words, gap=0.8 * mark_word["size"])
        columns = [
            (_bom_field(" ".join(w["text"].upper() for w in cell)), cell[0]["x0"])
            for cell in header
        ]
        if not any(name == "size" for name, _ in columns):
            continue
        right_edge = header[-1][-1]["x1"] + 4 * mark_word["size"]
        bounds = [
            (name, x0 - 3, columns[index + 1][1] - 3 if index + 1 < len(columns) else right_edge)
            for index, (name, x0) in enumerate(columns)
        ]
        body = [
            w
            for w in words
            if w["top"] > mark_word["bottom"] and bounds[0][1] <= w["x0"] < right_edge
        ]
        row_groups: list[list[dict]] = []
        for word in sorted(body, key=lambda w: (round(w["top"], 1), w["x0"])):
            if row_groups and abs(word["top"] - row_groups[-1][0]["top"]) <= 1.5:
                row_groups[-1].append(word)
            else:
                row_groups.append([word])
        pitch = None
        previous_top = mark_word["top"]
        for group in row_groups:
            top = group[0]["top"]
            if pitch is not None and top - previous_top > 2.5 * pitch:
                break
            pitch = pitch or top - previous_top
            previous_top = top
            cells = {
                name: " ".join(w["text"] for w in group if low <= w["x0"] < high)
                for name, low, high in bounds
                if name
            }
            mark = cells.get("mark", "").strip()
            if not MARK.match(mark):
                break
            if mark in rows:
                context.warn(f"piece mark {mark} is listed twice in the bill of materials")
                continue
            rows[mark] = BomRow(
                mark=mark,
                size=normalize_section(cells.get("size", "")),
                camber_in=_bom_camber(cells["camber"]) if "camber" in cells else None,
                tos_in=parse_length(cells["tos"]) if cells.get("tos") else None,
                qty=int(cells["qty"]) if cells.get("qty", "").isdigit() else 1,
                bbox=(
                    min(w["x0"] for w in group),
                    min(w["top"] for w in group),
                    max(w["x1"] for w in group),
                    max(w["bottom"] for w in group),
                ),
            )
        if rows:
            break
    return rows


def _bom_camber(text: str) -> float | None:
    value = text.strip().upper()
    if not value:
        return None
    if value in NO_CAMBER:
        return 0.0
    return parse_length(value if value.endswith('"') else value + '"')


# ---------------------------------------------------------------------------------------------
# Records


def _single(values: list, what: str, where: str, context: PageContext):
    distinct = list(dict.fromkeys(value for value in values if value is not None))
    if len(distinct) > 1:
        context.warn(f"{where} has conflicting {what} labels: {', '.join(map(str, distinct))}")
        return None
    return distinct[0] if distinct else None


def _build_member(
    segment: Segment,
    labels: list[LabelFacts],
    grid: Grid,
    points_per_foot: float,
    bom: dict[str, BomRow],
    default_tos_in: float | None,
    level: str | None,
    submittal_id: str | None,
    context: PageContext,
) -> DrawingMemberRecord | None:
    height = grid.page_height
    if segment.vertical:
        runs_along = "y"
        line = _coordinate(grid.x, (segment.x0 + segment.x1) / 2, points_per_foot)
        start = _coordinate(grid.y, height - segment.bottom, points_per_foot)
        end = _coordinate(grid.y, height - segment.top, points_per_foot)
    else:
        runs_along = "x"
        line = _coordinate(grid.y, height - (segment.top + segment.bottom) / 2, points_per_foot)
        start = _coordinate(grid.x, segment.x0, points_per_foot)
        end = _coordinate(grid.x, segment.x1, points_per_foot)
    location = f"{line}/{start}-{end}"
    where = f"member at {location} on {context.sheet}"

    size = _single([label.size for label in labels], "size", where, context)
    camber = _single([label.camber_in for label in labels], "camber", where, context)
    tos = _single([label.tos_in for label in labels], "top of steel", where, context)
    marks = list(dict.fromkeys(mark for label in labels for mark in label.marks))
    if len(marks) > 1:
        context.warn(f"{where} has more than one piece mark: {', '.join(marks)}")
    mark = marks[0] if marks else None

    if mark and bom:
        row = bom.get(mark)
        if row is None:
            context.warn(f"piece mark {mark} at {location} is not in the bill of materials")
        else:
            for what, label_value, bom_value in (
                ("size", size, row.size),
                ("camber", camber, row.camber_in),
                ("top of steel", tos, row.tos_in),
            ):
                if label_value is not None and bom_value is not None and label_value != bom_value:
                    context.warn(f"{mark}: the plan label and bill of materials disagree on {what}")
            size = row.size or size
            camber = row.camber_in if row.camber_in is not None else camber
            tos = row.tos_in if row.tos_in is not None else tos
    elif size is not None and camber is None:
        camber = 0.0  # Sizes labeled on the plan: no camber label means no camber.

    if size is None and mark is None:
        context.warn(f"{where} has no size or piece mark label")
    if tos is None:
        tos = default_tos_in

    boxes = [(segment.x0, segment.top, segment.x1, segment.bottom)]
    boxes += [label.line.bbox for label in labels]
    bbox = (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )
    return DrawingMemberRecord(
        external_id=f"{context.sheet}:{mark or location}",
        role=context.file.role,
        document=context.file.filename,
        page=context.page,
        sheet=context.sheet,
        level=level or "",
        runs_along=runs_along,
        line=line,
        start=start,
        end=end,
        size=size,
        camber_in=camber,
        tos_in=tos,
        mark=mark,
        submittal_id=submittal_id,
        bbox=tuple(round(value, 1) for value in bbox),
        source_ref=f"{context.file.filename}:page {context.page} (sheet {context.sheet})",
    )


def _check_bom_usage(
    bom: dict[str, BomRow], members: list[DrawingMemberRecord], context: PageContext
) -> None:
    shown = Counter(member.mark for member in members if member.mark)
    for mark, row in bom.items():
        if shown[mark] == 0:
            context.warn(f"piece mark {mark} is in the bill of materials but not on the plan")
        elif shown[mark] != row.qty:
            context.warn(
                f"piece mark {mark} is shown {shown[mark]} times but the bill of materials "
                f"lists {row.qty}"
            )


def _unique_ids(members: list[DrawingMemberRecord]) -> list[DrawingMemberRecord]:
    """A mark used more than once is told apart by its location, then by a counter."""
    counts = Counter(member.external_id for member in members)
    seen: Counter = Counter()
    unique = []
    for member in members:
        external_id = member.external_id
        if counts[external_id] > 1 and member.mark:
            external_id = f"{member.sheet}:{member.mark}@{member.location}"
        seen[external_id] += 1
        if seen[external_id] > 1:
            external_id = f"{external_id}#{seen[external_id]}"
        unique.append(replace(member, external_id=external_id))
    return unique
