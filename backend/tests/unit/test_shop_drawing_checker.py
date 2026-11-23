from dataclasses import replace

from app.checkers.registry import run_checkers
from app.checkers.severity import classify_severity
from app.checkers.shop_drawings import ShopDrawingChecker, match_members
from app.domain.enums import ConflictType, DrawingRole, Severity
from app.domain.records import (
    DrawingMemberRecord,
    DrawingSheetRecord,
    GridCoordinate,
    ProjectSnapshot,
    SubmittalRecord,
)

DESIGN, SHOP = DrawingRole.DESIGN, DrawingRole.SHOP
SUBMITTAL = SubmittalRecord(
    "S-03", "Steel shop drawings", party="Ironbridge Steel", source_ref="submittals.csv:row 3"
)


def g(grid: str, offset_ft: float = 0.0) -> GridCoordinate:
    return GridCoordinate(grid, offset_ft)


def member(role, line=g("B"), start=g("2"), end=g("3"), *, mark=None, level="4", **fields):
    sheet = "S-104" if role == DESIGN else "E-4"
    record = DrawingMemberRecord(
        external_id="",
        role=role,
        document=f"{sheet}.pdf",
        page=1,
        sheet=sheet,
        level=level,
        runs_along=fields.pop("runs_along", "y"),
        line=line,
        start=start,
        end=end,
        size=fields.pop("size", "W18x35"),
        camber_in=fields.pop("camber_in", 0.5),
        tos_in=fields.pop("tos_in", 463.5),
        mark=mark,
        submittal_id="S-03" if role == SHOP else None,
        bbox=(10.0, 20.0, 30.0, 40.0),
        source_ref=f"{sheet}.pdf:page 1 (sheet {sheet})",
    )
    return replace(record, external_id=f"{sheet}:{mark or record.location}", **fields)


def sheets(*levels_by_role):
    return [
        DrawingSheetRecord(f"{role}.pdf", 1, f"{role}-{level}", role, level, "S-03", 1)
        for role, level in levels_by_role
    ]


def run(design, shop, *, sheet_list=None, submittals=(SUBMITTAL,)):
    snapshot = ProjectSnapshot(
        submittals=list(submittals),
        drawing_sheets=sheet_list if sheet_list is not None else sheets((DESIGN, "4"), (SHOP, "4")),
        drawing_members=[*design, *shop],
    )
    return ShopDrawingChecker().check(snapshot)


def rules(result):
    return sorted(conflict.rule_id for conflict in result.conflicts)


def test_matching_members_are_clean():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12")])
    assert result.conflicts == []
    assert result.skipped == []


# STL-01
def test_lighter_section_is_flagged_as_high():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", size="W16x26")])
    (conflict,) = result.conflicts
    assert conflict.rule_id == "STL-01"
    assert conflict.type == ConflictType.SHOP_DRAWING
    assert conflict.title == "Level 4 B/2-3: 4B12 is detailed as W16x26, but S-104 calls for W18x35"
    assert conflict.facts["weight_change"] == "lighter"
    assert classify_severity("STL-01", None, facts=conflict.facts) == Severity.HIGH


def test_heavier_section_still_needs_approval_but_is_medium():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", size="W18x40")])
    (conflict,) = result.conflicts
    assert conflict.facts["weight_change"] == "heavier"
    assert classify_severity("STL-01", None, facts=conflict.facts) == Severity.MEDIUM


def test_missing_size_is_skipped_not_passed():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", size=None)])
    assert result.conflicts == []
    assert [(s.rule_id, s.item_id) for s in result.skipped] == [("STL-01", "E-4:4B12")]


# STL-04
def test_top_of_steel_within_a_sixteenth_is_allowed():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", tos_in=463.5 + 1 / 16)])
    assert result.conflicts == []


def test_top_of_steel_off_by_an_eighth_is_medium():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", tos_in=463.5 + 1 / 8)])
    (conflict,) = result.conflicts
    assert conflict.rule_id == "STL-04"
    assert '1/8" higher than 38\'-7 1/2"' in conflict.title
    assert classify_severity("STL-04", None, facts=conflict.facts) == Severity.MEDIUM


def test_top_of_steel_six_inches_low_is_high():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", tos_in=457.5)])
    (conflict,) = result.conflicts
    assert conflict.facts["difference_in"] == -6
    assert (conflict.facts["design_value"], conflict.facts["shop_value"]) == (
        "38'-7 1/2\"",
        "38'-1 1/2\"",
    )
    assert classify_severity("STL-04", None, facts=conflict.facts) == Severity.HIGH


# STL-05
def test_dropped_camber_is_flagged():
    result = run([member(DESIGN, camber_in=0.75)], [member(SHOP, mark="4G11", camber_in=0.0)])
    (conflict,) = result.conflicts
    assert conflict.rule_id == "STL-05"
    assert (conflict.facts["design_value"], conflict.facts["shop_value"]) == ('3/4"', "none")
    assert 'has no camber, but S-104 calls for 3/4" camber' in conflict.title


def test_unknown_camber_is_skipped():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", camber_in=None)])
    assert [s.rule_id for s in result.skipped] == ["STL-05"]


# STL-02 and STL-03
def test_missing_and_extra_members():
    design = [member(DESIGN), member(DESIGN, g("C"))]
    shop = [member(SHOP, mark="4B12"), member(SHOP, g("A", 10), g("1"), g("2"), mark="4B2")]
    result = run(design, shop)
    assert rules(result) == ["STL-02", "STL-03"]
    missing = next(c for c in result.conflicts if c.rule_id == "STL-02")
    extra = next(c for c in result.conflicts if c.rule_id == "STL-03")
    assert missing.affected_item_ids == ["S-104:C/2-3", "S-03"]
    assert extra.affected_item_ids == ["E-4:4B2", "S-03"]
    assert extra.facts["location"] == "A+10'/1-2"


def test_member_drawn_a_few_inches_off_still_matches():
    design = [member(DESIGN, g("A", 15))]
    shop = [member(SHOP, g("A", 15.5), mark="4B2")]
    assert run(design, shop).conflicts == []


def test_member_moved_two_feet_is_missing_and_extra():
    design = [member(DESIGN, g("A", 15))]
    shop = [member(SHOP, g("A", 17), mark="4B2")]
    assert rules(run(design, shop)) == ["STL-02", "STL-03"]


def test_members_running_different_ways_do_not_match():
    design = [member(DESIGN, g("2"), g("B"), g("C"), runs_along="x")]
    shop = [member(SHOP, g("2"), g("B"), g("C"), mark="4G6", runs_along="y")]
    assert rules(run(design, shop)) == ["STL-02", "STL-03"]


def test_matching_is_one_to_one():
    design = [member(DESIGN)]
    shop = [member(SHOP, mark="4B12"), member(SHOP, g("B", 0.5), mark="4B13")]
    pairs, missing, extra = match_members(design, shop)
    assert [(d.external_id, s.mark) for d, s in pairs] == [("S-104:B/2-3", "4B12")]
    assert missing == []
    assert [s.mark for s in extra] == ["4B13"]


# Coverage
def test_levels_without_shop_drawings_are_not_checked():
    result = run([member(DESIGN, level="5")], [], sheet_list=sheets((DESIGN, "5")))
    assert result.conflicts == []
    assert result.skipped == []


def test_shop_level_without_a_design_plan_is_skipped():
    result = run([], [member(SHOP, mark="4B12")], sheet_list=sheets((SHOP, "4")))
    assert result.conflicts == []
    assert [(s.rule_id, s.item_id) for s in result.skipped] == [("STL-02", "level 4")]


def test_shop_sheet_with_no_readable_members_is_skipped():
    empty = DrawingSheetRecord("shop.pdf", 2, "E-5", SHOP, "5", "S-03", 0)
    result = run([], [], sheet_list=[empty])
    assert ("STL-01", "E-5") in {(s.rule_id, s.item_id) for s in result.skipped}


# Citations
def test_conflicts_cite_both_drawings_and_the_submittal():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", size="W16x26")])
    (conflict,) = result.conflicts
    kinds = [(source.kind, source.external_id) for source in conflict.sources]
    assert kinds == [
        ("design_member", "S-104:B/2-3"),
        ("shop_member", "E-4:4B12"),
        ("submittal", "S-03"),
    ]
    shop_source = conflict.evidence["sources"][1]
    assert shop_source["document"] == "E-4.pdf"
    assert shop_source["page"] == 1
    assert shop_source["bbox"] == [10.0, 20.0, 30.0, 40.0]
    assert conflict.parties == ("Ironbridge Steel",)
    assert conflict.blocking_action.startswith("Return S-03 for correction")


def test_unknown_submittal_is_named_but_not_cited():
    result = run([member(DESIGN)], [member(SHOP, mark="4B12", size="W16x26")], submittals=())
    (conflict,) = result.conflicts
    assert [source.kind for source in conflict.sources] == ["design_member", "shop_member"]
    assert conflict.facts["submittal"] == "S-03"


def test_schedule_only_projects_are_unaffected():
    assert ShopDrawingChecker().check(ProjectSnapshot()).conflicts == []
    assert run_checkers(ProjectSnapshot()).conflicts == []
