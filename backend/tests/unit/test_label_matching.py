"""The label matchers: shared geometry, the four rules, and the reader's model fallback."""

import pytest

from app.matching.rules import rule1, rule2, rule3, rule4
from app.matching.sheet import Beam, Label, Line, Sheet, bbox_segment_distance, relation


def label(id_, text, x0, top, x1, bottom, angle=0.0):
    return Label(id_, text, (x0, top, x1, bottom), 8.0, angle)


def test_box_to_segment_distance():
    beam = Beam("B1", 0, 100, 200, 100)
    assert bbox_segment_distance((50, 80, 90, 92), beam) == pytest.approx(8.0)
    assert bbox_segment_distance((50, 95, 90, 105), beam) == 0.0  # text over the line
    assert bbox_segment_distance((210, 80, 230, 92), beam) == pytest.approx((10**2 + 8**2) ** 0.5)


def test_relation_sides_are_consistent():
    horizontal = Beam("B1", 200, 100, 0, 100)  # drawn right to left
    above = relation(label("L1", "W18x35", 50, 80, 90, 92), horizontal)
    below = relation(label("L2", "W18x35", 50, 108, 90, 120), horizontal)
    assert above.offset > 0 > below.offset
    vertical = Beam("B2", 100, 0, 100, 200)
    left = relation(label("L3", "W18x35", 80, 50, 92, 90, angle=90), vertical)
    assert left.offset > 0
    assert left.text_angle == pytest.approx(0.0)


def two_beams(gap: float) -> Sheet:
    """Two horizontal beams 60 points apart; one size label sits `gap` above the lower one."""
    beams = [Beam("B1", 0, 100, 200, 100), Beam("B2", 0, 160, 200, 160)]
    bottom = 160 - gap
    labels = [
        label("L1", "W18x35", 60, bottom - 8, 100, bottom),
        label("L2", "40K", 150, 140, 165, 148),  # an end reaction labels no beam
    ]
    return Sheet("t", labels, beams, [Line(0, 0, 0, 10)])


def test_rule1_has_a_20_point_limit_and_rule2_does_not():
    near, far = two_beams(4), two_beams(22)
    assert rule1(near)["L1"] == "B2"
    assert rule1(far)["L1"] is None
    assert rule2(far)["L1"] == "B2"
    for rule in (rule1, rule2, rule3, rule4):
        assert rule(near)["L2"] is None


def test_rule4_follows_the_sheet_pattern():
    """Every label sits 18 points above its beam. In the one narrow bay the label is nearer the
    beam above it, but the sheet's pattern says it belongs to the one below. (With even spacing
    the two readings would fit equally well, so the spacing is uneven.)"""
    ys = [100, 150, 190, 250, 300, 350]
    beams = [Beam(f"B{i}", 0, y, 200, y) for i, y in enumerate(ys)]
    labels = []
    for i in range(1, 6):
        bottom = ys[i] - 18
        labels.append(label(f"L{i}", "W18x35", 20 + 30 * i, bottom - 8, 60 + 30 * i, bottom))
    assert rule2(Sheet("t", labels, beams))["L2"] == "B1"  # nearest is the wrong beam
    sheet = Sheet("t", labels, beams)
    matches = rule4(sheet)
    assert all(matches[f"L{i}"] == f"B{i}" for i in range(1, 6))


def test_reader_falls_back_to_the_rule_when_the_model_cannot_load(monkeypatch, tmp_path):
    from pathlib import Path

    from app.domain.enums import DrawingRole
    from app.parsers import drawings

    sample = Path(__file__).resolve().parents[3] / "sample_data" / "documents"
    pdf = sample / "structural_framing_plans_S-104_to_S-106.pdf"
    monkeypatch.setattr(drawings, "_LABEL_MODEL", (None, "label model could not be loaded (test)"))
    file = drawings.DrawingFile(DrawingRole.DESIGN, pdf.name, pdf.read_bytes())
    by_model = drawings.parse_drawing_pdf(file, label_matcher="model")
    by_rule = drawings.parse_drawing_pdf(file, label_matcher="rule")
    assert [m.size for m in by_model.records] == [m.size for m in by_rule.records]
    assert any("could not be loaded" in w.message for w in by_model.warnings)
