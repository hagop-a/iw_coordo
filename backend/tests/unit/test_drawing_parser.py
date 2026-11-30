import importlib.util
import sys
from pathlib import Path

import pytest

from app.domain.enums import DrawingRole
from app.parsers.drawings import DrawingFile, parse_drawing_pdf

SAMPLE_DATA_DIR = Path(__file__).resolve().parents[3] / "sample_data"
DESIGN_PDF = "structural_framing_plans_S-104_to_S-106.pdf"
SHOP_PDF = "S-03_steel_shop_drawings_L4-L6.pdf"

# The sample data generator's PDF writer builds small plans for the edge cases below.
spec = importlib.util.spec_from_file_location("sample_drawings", SAMPLE_DATA_DIR / "drawings.py")
gen = importlib.util.module_from_spec(spec)
sys.modules["sample_drawings"] = gen
spec.loader.exec_module(gen)


def parse(role: DrawingRole, name: str):
    content = (SAMPLE_DATA_DIR / "documents" / name).read_bytes()
    return parse_drawing_pdf(DrawingFile(role, name, content))


@pytest.fixture(scope="module")
def design():
    return parse(DrawingRole.DESIGN, DESIGN_PDF)


@pytest.fixture(scope="module")
def shop():
    return parse(DrawingRole.SHOP, SHOP_PDF)


def members_by_id(result):
    return {member.external_id: member for member in result.records}


# Sample drawings


def test_design_set_reads_every_sheet_without_warnings(design):
    assert design.errors == []
    assert design.warnings == []
    assert [(s.sheet, s.level, s.member_count) for s in design.sheets] == [
        ("S-104", "4", 43),
        ("S-105", "5", 43),
        ("S-106", "6", 43),
    ]
    assert all(member.size for member in design.records)


def test_design_labels_and_general_notes(design):
    members = members_by_id(design)
    girder = members["S-104:3/C-D"]
    assert (girder.size, girder.camber_in, girder.tos_in) == ("W24x55", 0.75, 463.5)
    assert girder.runs_along == "x"
    # No camber label means no camber; no TOS label means the general note's elevation.
    edge = members["S-104:1/A-B"]
    assert (edge.size, edge.camber_in, edge.tos_in) == ("W21x44", 0.0, 463.5)
    # A local TOS note on the plan overrides the general note.
    assert members["S-104:A+15'/1-2"].tos_in == 462.0
    assert members["S-106:2/B-C"].tos_in == 775.5


def test_shop_set_joins_piece_marks_to_the_bill_of_materials(shop):
    assert shop.errors == []
    assert shop.warnings == []
    assert [(s.sheet, s.level, s.submittal_id, s.member_count) for s in shop.sheets] == [
        ("E-4", "4", "S-03", 43),
        ("E-5", "5", "S-03", 43),
        ("E-6", "6", "S-03", 43),
    ]
    members = members_by_id(shop)
    assert members["E-4:4B12"].location == "B/2-3"
    assert members["E-4:4B12"].size == "W16x26"  # The BOM says W16X26.
    assert members["E-4:4G11"].camber_in == 0.0  # A dash in the camber column.
    assert members["E-6:6G6"].tos_in == 769.5
    assert members["E-5:5B2"].location == "A+10'/1-2"
    assert "C+15'/3-4" not in {m.location for m in shop.records if m.level == "5"}


def test_members_cite_their_page_and_position(shop):
    member = members_by_id(shop)["E-6:6G6"]
    assert member.page == 3
    assert member.source_ref == f"{SHOP_PDF}:page 3 (sheet E-6)"
    x0, top, x1, bottom = member.bbox
    assert 0 < x0 < x1 < gen.PAGE_W and 0 < top <= bottom < gen.PAGE_H


# Edge cases built with the generator's PDF writer


def plan(*members, bom=None, scale=True, title="ERECTION PLAN - LEVEL 9", sheet="E-9"):
    page = gen.Page()
    gen.draw_grid(page)
    for member, labels in members:
        gen.draw_member(page, member, labels)
    page.text(300, 1420, title, size=20, bold=True)
    if scale:
        page.text(300, 1396, 'SCALE: 1/8" = 1\'-0"', size=10)
    page.text(2200, 54, sheet, size=28, bold=True)
    if bom is not None:
        columns = [("MARK", 0), ("SIZE", 70), ("CAMBER", 160), ("TOS EL.", 240), ("QTY", 340)]
        for name, offset in columns:
            page.text(1600 + offset, 1604, name, size=9, bold=True)
        for index, row in enumerate(bom):
            for (_, offset), value in zip(columns, row, strict=True):
                page.text(1600 + offset, 1589 - 15 * index, value, size=9)
    return page


def read(tmp_path, *pages, role=DrawingRole.SHOP):
    path = tmp_path / "plan.pdf"
    gen.write_pdf(path, list(pages), "test")
    return parse_drawing_pdf(DrawingFile(role, "plan.pdf", path.read_bytes()))


BEAM_A = gen.Member("B", 0, 0, 0, 30, "W16x26")
BEAM_B = gen.Member("B", 30, 0, 30, 30, "W16x26")


def test_marks_missing_from_either_the_plan_or_the_bill_of_materials_are_warned(tmp_path):
    bom = [("9B1", "W16X26", "-", "38'-7 1/2\"", "1"), ("9B5", "W12X14", "-", "38'-7 1/2\"", "1")]
    result = read(tmp_path, plan((BEAM_A, ["9B1"]), (BEAM_B, ["9B7"]), bom=bom))
    messages = [warning.message for warning in result.warnings]
    assert any(
        "9B7" in message and "not in the bill of materials" in message for message in messages
    )
    assert any("9B5" in message and "not on the plan" in message for message in messages)
    members = members_by_id(result)
    assert members["E-9:9B1"].size == "W16x26"
    assert members["E-9:9B7"].size is None


def test_plan_label_that_disagrees_with_the_bill_of_materials_is_warned(tmp_path):
    bom = [("9B1", "W16X26", "-", "38'-7 1/2\"", "1")]
    result = read(tmp_path, plan((BEAM_A, ["9B1 W18x35"]), bom=bom))
    assert any("disagree on size" in warning.message for warning in result.warnings)
    assert members_by_id(result)["E-9:9B1"].size == "W16x26"


def test_quantity_must_match_how_often_a_mark_is_shown(tmp_path):
    bom = [("9B1", "W16X26", "-", "38'-7 1/2\"", "3")]
    result = read(tmp_path, plan((BEAM_A, ["9B1"]), (BEAM_B, ["9B1"]), bom=bom))
    assert any("shown 2 times" in warning.message for warning in result.warnings)
    assert {m.external_id for m in result.records} == {"E-9:9B1@A/1-2", "E-9:9B1@B/1-2"}


def test_unlabeled_member_is_warned(tmp_path):
    result = read(tmp_path, plan((BEAM_A, [])), role=DrawingRole.DESIGN)
    assert any("no size or piece mark" in warning.message for warning in result.warnings)


def test_sheet_without_a_scale_is_an_error(tmp_path):
    result = read(tmp_path, plan((BEAM_A, ["W16x26"]), scale=False))
    assert any("no drawing scale" in error.message for error in result.errors)
    assert result.records == []


def test_sheet_without_a_level_is_an_error(tmp_path):
    result = read(tmp_path, plan((BEAM_A, ["W16x26"]), title="FRAMING PLAN"))
    assert any("no level found" in error.message for error in result.errors)


def test_a_file_without_plans_is_one_warning_that_counts_the_reasons(tmp_path):
    cover = gen.Page()
    cover.text(300, 900, "COVER SHEET", size=20)
    result = read(tmp_path, cover, cover)
    assert result.errors == []
    assert [warning.message for warning in result.warnings] == [
        "no framing or erection plan found, so the file was not checked "
        "(2 pages: no grid lines with grid bubbles found)"
    ]


def test_cover_page_before_a_plan_is_skipped_quietly(tmp_path):
    cover = gen.Page()
    cover.text(300, 900, "COVER SHEET", size=20)
    result = read(tmp_path, cover, plan((BEAM_A, ["W16x26"])))
    assert result.errors == []
    assert [sheet.page for sheet in result.sheets] == [2]


def test_unreadable_file_is_an_error():
    result = parse_drawing_pdf(DrawingFile(DrawingRole.SHOP, "notes.pdf", b"not a pdf"))
    assert result.errors and "not a readable PDF" in result.errors[0].message
    assert str(result.errors[0]).startswith("notes.pdf (file)")


def test_page_problems_name_the_page(tmp_path):
    result = read(tmp_path, plan((BEAM_A, ["W16x26"]), scale=False))
    assert str(result.errors[0]).startswith("plan.pdf (page 1)")


# Drawing conventions from other offices: title block fields, vertical labels, ordinal floors


def rotated_text(page, x, y, value, size=8.0):
    """Text that reads bottom to top, as CAD writes labels along vertical members."""
    page.ops.append(f"BT /F1 {size:g} Tf 0 1 -1 0 {x:.2f} {y:.2f} Tm ({value}) Tj ET")


def title_block_plan(*members, title="LEVEL 9 FRAMING / ERECTION PLAN - AREA A", notes=()):
    """A plan whose title block puts each value on the line under its label."""
    page = plan(*members, scale=False, title=title, sheet="0512-009")
    for index, (label, value) in enumerate(
        [("SCALE", '1/8" = 1\'-0"'), ("SUBMITTAL", "051200-01 Rev 2 Spec 05 12 00")]
    ):
        page.text(2000, 300 - 40 * index, label, size=8)
        page.text(2000, 288 - 40 * index, value, size=9)
    for index, note in enumerate(notes):
        page.text(300, 1370 - 14 * index, note, size=9)
    return page


def test_title_block_fields_below_their_labels(tmp_path):
    result = read(tmp_path, title_block_plan((BEAM_A, ["W16x26 B901"])))
    assert result.errors == []
    (sheet,) = result.sheets
    assert (sheet.sheet, sheet.level, sheet.submittal_id, sheet.revision) == (
        "0512-009", "9", "051200-01", 2,
    )  # fmt: skip
    assert members_by_id(result)["0512-009:B901"].size == "W16x26"


def test_tos_note_with_periods_and_equals_sign(tmp_path):
    note = "T.O.S. EL. = 14'-2 3/4\" U.N.O. (FIN. FLR 14'-8\")."
    result = read(tmp_path, title_block_plan((BEAM_A, ["W16x26 B901"]), notes=[note]))
    assert members_by_id(result)["0512-009:B901"].tos_in == 14 * 12 + 2.75


def test_ordinal_floor_title_is_a_numbered_level(tmp_path):
    page = plan((BEAM_A, ["W16x26"]), title="SECOND FLOOR FRAMING PLAN", sheet="S-102")
    (sheet,) = read(tmp_path, page, role=DrawingRole.DESIGN).sheets
    assert sheet.level == "2"


def test_vertical_label_goes_to_the_vertical_member_beside_it(tmp_path):
    girder = gen.Member("G", 30, 0, 30, 30, "W24x55")  # Runs up the page on grid 2.
    beam = gen.Member("B", 0, 6, 30, 6, "W16x26")  # Runs straight through the girder's label.
    page = plan((girder, []), (beam, ["W16x26 B9"]))
    x, y = gen.to_page(30, 4)
    rotated_text(page, x - 6, y, "W24x55 G9")
    members = members_by_id(read(tmp_path, page))
    assert (members["E-9:G9"].size, members["E-9:G9"].runs_along) == ("W24x55", "y")
    assert members["E-9:B9"].size == "W16x26"


def test_new_style_piece_mark_is_read(tmp_path):
    result = read(tmp_path, plan((BEAM_A, ["W12x19 B3X1"])))
    assert members_by_id(result)["E-9:B3X1"].size == "W12x19"


def test_other_plans_on_the_grid_are_skipped_quietly_beside_a_framing_plan(tmp_path):
    plumbing = plan(title="SECOND FLOOR PLUMBING PLAN", sheet="P-102")
    result = read(tmp_path, plumbing, plan((BEAM_A, ["W16x26"])))
    assert result.errors == [] and result.warnings == []
    assert [sheet.page for sheet in result.sheets] == [2]
    alone = read(tmp_path, plumbing)
    assert alone.errors == []
    assert "1 page: not titled as a framing or erection plan" in alone.warnings[0].message
