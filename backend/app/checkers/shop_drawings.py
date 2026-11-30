"""Shop drawing checker: rules STL-01 through STL-06.

Compares each steel member on a fabricator's erection plans with the member at the same grid
location on the engineer's framing plan for that level. Every value compared was read from the
drawings by code (app.parsers.drawings); nothing here is estimated.

ASSUMPTION: the shop drawing sheets for a level together cover the whole level, so a design member
with no counterpart on any of them is missing. A submittal for part of a level would need its
extent stated. A level split across sheets (Area A and Area B) is read as one plan, and a member
drawn on two of them (a girder on the match line) is one member when the copies agree.
ASSUMPTION: only the latest revision of a submittal is checked. Sheets from an earlier revision
that a later one replaces are skipped.
ASSUMPTION: members within MATCH_TOLERANCE_FT of each other at both ends are the same member.
ASSUMPTION: a design member with no match and an unmatched shop member that spans the same grids,
runs the same way, and sits up to MAX_SHIFT_FT away along the same grid line is the same member
drawn in the wrong place (STL-06), if their piece marks match or, without matching marks, their
sizes do.
ASSUMPTION: elevations and cambers are detailed to the nearest 1/16 in, so smaller differences are
rounding rather than conflicts.
ASSUMPTION: any change of section needs the engineer of record's approval, including a heavier
one, because it changes connections and weight. Lighter sections are rated more severe.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace

from app.checkers.base import (
    CheckResult,
    DetectedConflict,
    SkippedCheck,
    SourceRecord,
    known_parties,
)
from app.domain.enums import ConflictType, DrawingRole
from app.domain.records import (
    DrawingMemberRecord,
    DrawingSheetRecord,
    GridCoordinate,
    ProjectSnapshot,
    SubmittalRecord,
)
from app.domain.units import format_feet_inches, format_inches, section_weight

MATCH_TOLERANCE_FT = 1.0
MAX_SHIFT_FT = 5.0
VALUE_TOLERANCE_IN = 1 / 16

Pair = tuple[DrawingMemberRecord, DrawingMemberRecord]


def _axis_gap(design: GridCoordinate, shop: GridCoordinate) -> float | None:
    return abs(design.offset_ft - shop.offset_ft) if design.grid == shop.grid else None


def _match_gap(design: DrawingMemberRecord, shop: DrawingMemberRecord) -> float | None:
    if design.runs_along != shop.runs_along:
        return None
    gaps = [
        _axis_gap(design.line, shop.line),
        _axis_gap(design.start, shop.start),
        _axis_gap(design.end, shop.end),
    ]
    if any(gap is None or gap > MATCH_TOLERANCE_FT for gap in gaps):
        return None
    return max(gaps)


def match_members(
    design: list[DrawingMemberRecord], shop: list[DrawingMemberRecord]
) -> tuple[list[Pair], list[DrawingMemberRecord], list[DrawingMemberRecord]]:
    """Pair members one to one, closest first. Returns pairs, unmatched design, unmatched shop."""
    candidates = sorted(
        (gap, i, j)
        for i, design_member in enumerate(design)
        for j, shop_member in enumerate(shop)
        if (gap := _match_gap(design_member, shop_member)) is not None
    )
    used_design, used_shop, pairs = set(), set(), []
    for _, i, j in candidates:
        if i in used_design or j in used_shop:
            continue
        used_design.add(i)
        used_shop.add(j)
        pairs.append((design[i], shop[j]))
    missing = [member for i, member in enumerate(design) if i not in used_design]
    extra = [member for j, member in enumerate(shop) if j not in used_shop]
    return pairs, missing, extra


def _shift_ft(design: DrawingMemberRecord, shop: DrawingMemberRecord) -> float | None:
    """How far the shop member sits from the design member along the same line, if it is the
    same member moved, else None."""
    if design.runs_along != shop.runs_along or design.line.grid != shop.line.grid:
        return None
    for design_end, shop_end in ((design.start, shop.start), (design.end, shop.end)):
        gap = _axis_gap(design_end, shop_end)
        if gap is None or gap > MATCH_TOLERANCE_FT:
            return None
    same_mark = design.mark is not None and design.mark == shop.mark
    same_size = design.size is not None and design.size == shop.size
    if not (same_mark or same_size):
        return None
    shift = abs(shop.line.offset_ft - design.line.offset_ft)
    return shift if MATCH_TOLERANCE_FT < shift <= MAX_SHIFT_FT else None


def match_moved(
    missing: list[DrawingMemberRecord], extra: list[DrawingMemberRecord]
) -> tuple[list[Pair], list[DrawingMemberRecord], list[DrawingMemberRecord]]:
    """Pair design members missing from the shop drawings with shop members drawn nearby."""
    candidates = sorted(
        (shift, i, j)
        for i, design_member in enumerate(missing)
        for j, shop_member in enumerate(extra)
        if (shift := _shift_ft(design_member, shop_member)) is not None
    )
    used_design, used_shop, pairs = set(), set(), []
    for _, i, j in candidates:
        if i in used_design or j in used_shop:
            continue
        used_design.add(i)
        used_shop.add(j)
        pairs.append((missing[i], extra[j]))
    still_missing = [member for i, member in enumerate(missing) if i not in used_design]
    still_extra = [member for j, member in enumerate(extra) if j not in used_shop]
    return pairs, still_missing, still_extra


def merge_sheet_copies(members: list[DrawingMemberRecord]) -> list[DrawingMemberRecord]:
    """A member drawn on two sheets of the same level is kept once, with what either copy says.
    Copies that disagree on a value are both kept, so the disagreement is reported."""
    kept: list[DrawingMemberRecord] = []
    for member in members:
        twin_index = next(
            (
                index
                for index, other in enumerate(kept)
                if other.sheet != member.sheet
                and _match_gap(other, member) is not None
                and _copies_agree(other, member)
            ),
            None,
        )
        if twin_index is None:
            kept.append(member)
            continue
        twin = kept[twin_index]
        kept[twin_index] = replace(
            twin,
            **{
                name: getattr(member, name)
                for name in ("size", "camber_in", "tos_in", "mark")
                if getattr(twin, name) is None
            },
        )
    return kept


def _copies_agree(first: DrawingMemberRecord, second: DrawingMemberRecord) -> bool:
    return all(
        a is None or b is None or a == b
        for a, b in (
            (first.size, second.size),
            (first.camber_in, second.camber_in),
            (first.tos_in, second.tos_in),
            (first.mark, second.mark),
        )
    )


def _latest_revisions(
    sheets: list[DrawingSheetRecord],
) -> tuple[list[DrawingSheetRecord], list[DrawingSheetRecord]]:
    """Split shop sheets into current ones and those a later revision of the submittal replaces."""
    latest: dict[str, int] = {}
    for sheet in sheets:
        if sheet.role == DrawingRole.SHOP and sheet.submittal_id and sheet.revision is not None:
            latest[sheet.submittal_id] = max(latest.get(sheet.submittal_id, 0), sheet.revision)
    current, superseded = [], []
    for sheet in sheets:
        newest = latest.get(sheet.submittal_id or "")
        is_old = (
            sheet.role == DrawingRole.SHOP and newest is not None and (sheet.revision or 0) < newest
        )
        (superseded if is_old else current).append(sheet)
    return current, superseded


def _level_key(level: str) -> tuple[int, str]:
    return (int(level), "") if level.isdigit() else (10_000, level)


def _camber_text(camber_in: float | None) -> str | None:
    if camber_in is None:
        return None
    return "none" if camber_in == 0 else format_inches(camber_in)


def _camber_phrase(camber_in: float) -> str:
    return "no camber" if camber_in == 0 else f"{format_inches(camber_in)} camber"


def _member_source(member: DrawingMemberRecord) -> SourceRecord:
    kind = "design_member" if member.role == DrawingRole.DESIGN else "shop_member"
    label = f"{member.mark} " if member.mark else ""
    return SourceRecord(
        kind,
        member.external_id,
        member.source_ref,
        f"{label}{member.size or 'unlabeled member'} at {member.location}",
        document=member.document,
        page=member.page,
        bbox=member.bbox,
    )


class ShopDrawingChecker:
    name = "shop_drawings"

    def check(self, snapshot: ProjectSnapshot) -> CheckResult:
        return _Review(snapshot).run()


class _Review:
    """One run of the checker. Holds the snapshot's submittals so conflicts can cite them."""

    def __init__(self, snapshot: ProjectSnapshot) -> None:
        self.snapshot = snapshot
        self.submittals = {s.external_id: s for s in snapshot.submittals}

    def run(self) -> CheckResult:
        snapshot = self.snapshot
        result = CheckResult()
        current, superseded = _latest_revisions(snapshot.drawing_sheets)
        old_pages = {(sheet.document, sheet.page) for sheet in superseded}
        for document in sorted({sheet.document for sheet in superseded}):
            sheet = next(s for s in superseded if s.document == document)
            reason = f"an earlier revision of submittal {sheet.submittal_id}, so it was not checked"
            result.skipped.append(SkippedCheck("STL-02", document, reason))
        members: dict[tuple[DrawingRole, str], list[DrawingMemberRecord]] = defaultdict(list)
        for member in snapshot.drawing_members:
            if (member.document, member.page) not in old_pages:
                members[(member.role, member.level)].append(member)
        sheets: dict[tuple[DrawingRole, str], list[DrawingSheetRecord]] = defaultdict(list)
        for sheet in current:
            if sheet.role == DrawingRole.SHOP and sheet.member_count == 0:
                result.skipped.append(
                    SkippedCheck("STL-01", sheet.sheet, "no members could be read from this sheet")
                )
            if sheet.level:
                sheets[(sheet.role, sheet.level)].append(sheet)

        shop_levels = {level for role, level in sheets if role == DrawingRole.SHOP}
        for level in sorted(shop_levels, key=_level_key):
            design_sheets = sheets.get((DrawingRole.DESIGN, level), [])
            shop_sheets = sheets[(DrawingRole.SHOP, level)]
            if not design_sheets:
                reason = "no design framing plan for this level"
                result.skipped.append(SkippedCheck("STL-02", f"level {level}", reason))
                continue
            self._check_level(
                level,
                merge_sheet_copies(members[(DrawingRole.DESIGN, level)]),
                merge_sheet_copies(members[(DrawingRole.SHOP, level)]),
                shop_sheets,
                result,
            )
        return result

    # -----------------------------------------------------------------------------------------

    def _context(self, submittal_id: str | None) -> tuple[str, list[SourceRecord], tuple]:
        submittal: SubmittalRecord | None = self.submittals.get(submittal_id or "")
        name = submittal_id or "the shop drawings"
        if submittal is None:
            return name, [], ()
        source = SourceRecord(
            "submittal", submittal.external_id, submittal.source_ref, submittal.name
        )
        return name, [source], known_parties(submittal.party)

    def _conflict(
        self,
        rule_id: str,
        title: str,
        members: Iterable[DrawingMemberRecord],
        facts: dict,
        action: str,
        submittal_id: str | None,
    ) -> DetectedConflict:
        _, submittal_sources, parties = self._context(submittal_id)
        return DetectedConflict(
            type=ConflictType.SHOP_DRAWING,
            rule_id=rule_id,
            title=title,
            sources=(*(_member_source(member) for member in members), *submittal_sources),
            facts={"submittal": submittal_id, **facts},
            blocking_action=action,
            parties=parties,
        )

    def _check_level(
        self,
        level: str,
        design: list[DrawingMemberRecord],
        shop: list[DrawingMemberRecord],
        shop_sheets: list[DrawingSheetRecord],
        result: CheckResult,
    ) -> None:
        pairs, missing, extra = match_members(design, shop)
        moved, missing, extra = match_moved(missing, extra)
        for design_member, shop_member in sorted(moved, key=lambda pair: pair[1].external_id):
            self._report_moved(level, design_member, shop_member, result)
        for design_member, shop_member in sorted(
            [*pairs, *moved], key=lambda pair: pair[1].external_id
        ):
            self._check_size(level, design_member, shop_member, result)
            self._check_tos(level, design_member, shop_member, result)
            self._check_camber(level, design_member, shop_member, result)
        for member in sorted(missing, key=lambda m: m.external_id):
            self._report_missing(level, member, shop_sheets, result)
        for member in sorted(extra, key=lambda m: m.external_id):
            self._report_extra(level, member, result)

    def _base_facts(self, level: str, design: DrawingMemberRecord, shop: DrawingMemberRecord):
        return {
            "level": level,
            "location": design.location,
            "design_sheet": design.sheet,
            "shop_sheet": shop.sheet,
            "shop_mark": shop.mark,
        }

    def _check_size(self, level, design, shop, result: CheckResult) -> None:
        """STL-01: the shop drawing details a different section than the design calls for."""
        if design.size is None or shop.size is None:
            sheet = design.sheet if design.size is None else shop.sheet
            result.skipped.append(SkippedCheck("STL-01", shop.external_id, f"no size on {sheet}"))
            return
        if design.size == shop.size:
            return
        design_weight, shop_weight = section_weight(design.size), section_weight(shop.size)
        if design_weight is None or shop_weight is None or design_weight == shop_weight:
            weight_change = "unknown" if None in (design_weight, shop_weight) else "same weight"
        else:
            weight_change = "lighter" if shop_weight < design_weight else "heavier"
        mark = shop.mark or "the member"
        submittal, _, _ = self._context(shop.submittal_id)
        result.conflicts.append(
            self._conflict(
                "STL-01",
                f"Level {level} {design.location}: {mark} is detailed as {shop.size}, "
                f"but {design.sheet} calls for {design.size}",
                (design, shop),
                {
                    **self._base_facts(level, design, shop),
                    "attribute": "size",
                    "design_value": design.size,
                    "shop_value": shop.size,
                    "weight_change": weight_change,
                },
                f"Return {submittal} for correction: {mark} must be {design.size} per "
                f"{design.sheet}, unless the engineer of record accepts {shop.size} in writing.",
                shop.submittal_id,
            )
        )

    def _check_tos(self, level, design, shop, result: CheckResult) -> None:
        """STL-04: the shop drawing sets the member at a different top of steel elevation."""
        if design.tos_in is None or shop.tos_in is None:
            sheet = design.sheet if design.tos_in is None else shop.sheet
            reason = f"no top of steel on {sheet}"
            result.skipped.append(SkippedCheck("STL-04", shop.external_id, reason))
            return
        difference = shop.tos_in - design.tos_in
        if abs(difference) <= VALUE_TOLERANCE_IN:
            return
        mark = shop.mark or "the member"
        direction = "lower" if difference < 0 else "higher"
        design_tos, shop_tos = format_feet_inches(design.tos_in), format_feet_inches(shop.tos_in)
        submittal, _, _ = self._context(shop.submittal_id)
        result.conflicts.append(
            self._conflict(
                "STL-04",
                f"Level {level} {design.location}: {mark} top of steel is {shop_tos}, "
                f"{format_inches(abs(difference))} {direction} than {design_tos} on {design.sheet}",
                (design, shop),
                {
                    **self._base_facts(level, design, shop),
                    "attribute": "top_of_steel",
                    "design_value": design_tos,
                    "shop_value": shop_tos,
                    "difference_in": round(difference, 4),
                },
                f"Return {submittal} for correction: set {mark} top of steel to {design_tos} "
                f"per {design.sheet}.",
                shop.submittal_id,
            )
        )

    def _check_camber(self, level, design, shop, result: CheckResult) -> None:
        """STL-05: the shop drawing cambers the member differently than the design."""
        if design.camber_in is None or shop.camber_in is None:
            sheet = design.sheet if design.camber_in is None else shop.sheet
            result.skipped.append(SkippedCheck("STL-05", shop.external_id, f"no camber on {sheet}"))
            return
        if abs(shop.camber_in - design.camber_in) <= VALUE_TOLERANCE_IN:
            return
        mark = shop.mark or "the member"
        submittal, _, _ = self._context(shop.submittal_id)
        result.conflicts.append(
            self._conflict(
                "STL-05",
                f"Level {level} {design.location}: {mark} has {_camber_phrase(shop.camber_in)}, "
                f"but {design.sheet} calls for {_camber_phrase(design.camber_in)}",
                (design, shop),
                {
                    **self._base_facts(level, design, shop),
                    "attribute": "camber",
                    "design_value": _camber_text(design.camber_in),
                    "shop_value": _camber_text(shop.camber_in),
                },
                f"Return {submittal} for correction: {mark} needs "
                f"{_camber_phrase(design.camber_in)} per {design.sheet}.",
                shop.submittal_id,
            )
        )

    def _report_moved(self, level, design, shop, result: CheckResult) -> None:
        """STL-06: the shop drawing places the member somewhere other than the design does."""
        mark = shop.mark or "the member"
        shift = format_feet_inches(abs(shop.line.offset_ft - design.line.offset_ft) * 12)
        submittal, _, _ = self._context(shop.submittal_id)
        result.conflicts.append(
            self._conflict(
                "STL-06",
                f"Level {level} {design.location}: {mark} is detailed at {shop.location}, "
                f"{shift} from where {design.sheet} shows it",
                (design, shop),
                {
                    **self._base_facts(level, design, shop),
                    "attribute": "location",
                    "design_value": design.location,
                    "shop_value": shop.location,
                    "shift": shift,
                },
                f"Return {submittal} for correction: locate {mark} at {design.location} per "
                f"{design.sheet}, unless the engineer of record accepts the new location in "
                f"writing.",
                shop.submittal_id,
            )
        )

    def _report_missing(self, level, design, shop_sheets: list[DrawingSheetRecord], result) -> None:
        """STL-02: a member on the design framing plan is not on the shop drawings."""
        submittal_id = shop_sheets[0].submittal_id
        submittal, _, _ = self._context(submittal_id)
        size = design.size or "member"
        result.conflicts.append(
            self._conflict(
                "STL-02",
                f"Level {level} {design.location}: the {size} on {design.sheet} is missing "
                f"from the shop drawings",
                (design,),
                {
                    "level": level,
                    "location": design.location,
                    "design_sheet": design.sheet,
                    "design_mark": design.mark,
                    "shop_sheet": ", ".join(sheet.sheet for sheet in shop_sheets),
                    "attribute": "member",
                    "design_value": design.size,
                    "shop_value": None,
                },
                f"Return {submittal} for correction: add the {size} at {design.location} "
                f"shown on {design.sheet}.",
                submittal_id,
            )
        )

    def _report_extra(self, level, shop, result) -> None:
        """STL-03: a member on the shop drawings is not on the design framing plan."""
        submittal, _, _ = self._context(shop.submittal_id)
        mark = shop.mark or "an unmarked member"
        result.conflicts.append(
            self._conflict(
                "STL-03",
                f"Level {level} {shop.location}: {mark} ({shop.size or 'no size'}) on "
                f"{shop.sheet} is not on the design drawings",
                (shop,),
                {
                    "level": level,
                    "location": shop.location,
                    "shop_sheet": shop.sheet,
                    "shop_mark": shop.mark,
                    "attribute": "member",
                    "design_value": None,
                    "shop_value": shop.size,
                },
                f"Confirm {mark} with the engineer of record. Remove it from {submittal} unless "
                f"the design is revised to include it.",
                shop.submittal_id,
            )
        )
