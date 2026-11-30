import csv
import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from app.checkers.registry import run_checkers
from app.parsers.bundle import build_snapshot

BACKEND_DIR = Path(__file__).resolve().parents[2]
SAMPLE_DATA_DIR = BACKEND_DIR.parent / "sample_data"

spec = importlib.util.spec_from_file_location("run_eval", BACKEND_DIR / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(spec)
sys.modules["run_eval"] = run_eval
spec.loader.exec_module(run_eval)


@pytest.mark.parametrize("schedule", ["csv", "xer"])
def test_sample_data_scores_full_precision_and_recall(schedule):
    report = run_eval.evaluate(schedule)
    assert report.missed == []
    assert [c.title for c in report.false_positives] == []
    assert report.slip_mismatches == []
    assert report.recall == 1.0
    assert report.precision == 1.0


def test_csv_and_xer_schedules_find_identical_conflicts():
    csv_report = run_eval.evaluate("csv")
    xer_report = run_eval.evaluate("xer")

    def summary(report):
        return {
            (c.fingerprint, c.slip_days, c.latest_feasible_date)
            for c in report.check_result.conflicts
        }

    assert summary(csv_report) == summary(xer_report)


def test_sample_project_is_the_requested_size():
    def rows(name):
        with (SAMPLE_DATA_DIR / name).open() as handle:
            return list(csv.DictReader(handle))

    assert 55 <= len(rows("activities.csv")) <= 70
    assert len(rows("submittals.csv")) == 15
    assert len(rows("procurement.csv")) == 8


def test_eval_covers_every_rule_and_relationship_type():
    expected = run_eval.json.loads(run_eval.EXPECTED_PATH.read_text())["conflicts"]
    assert {item["rule_id"] for item in expected} == {
        "SEQ-01", "SEQ-02", "SEQ-03", "SEQ-04", "PROC-01", "PROC-02", "PROC-03",
        "STL-01", "STL-02", "STL-03", "STL-04", "STL-05", "STL-06",
    }  # fmt: skip
    conflicts = run_eval.evaluate("csv").check_result.conflicts
    relationships = {c.facts["relationship"] for c in conflicts if c.rule_id == "SEQ-01"}
    assert relationships == {"FS", "SS", "FF", "SF"}


def test_compare_reports_misses_and_false_positives():
    conflicts = run_eval.evaluate("csv").check_result
    expected = run_eval.json.loads(run_eval.EXPECTED_PATH.read_text())["conflicts"]

    total = len(expected)
    without_one = replace(conflicts, conflicts=conflicts.conflicts[1:])
    missed = run_eval.compare(without_one, expected)
    assert len(missed.missed) == 1
    assert missed.recall == pytest.approx((total - 1) / total)
    assert not missed.passed

    fewer_expected = run_eval.compare(conflicts, expected[1:])
    assert len(fewer_expected.false_positives) == 1
    assert fewer_expected.precision == pytest.approx((total - 1) / total)


def test_compare_reports_wrong_slip():
    conflicts = run_eval.evaluate("csv").check_result
    expected = run_eval.json.loads(run_eval.EXPECTED_PATH.read_text())["conflicts"]
    expected[0] = {**expected[0], "expected_slip_days": 999}
    assert run_eval.compare(conflicts, expected).slip_mismatches


def test_compare_reports_a_misread_drawing_value():
    conflicts = run_eval.evaluate("csv").check_result
    expected = run_eval.json.loads(run_eval.EXPECTED_PATH.read_text())["conflicts"]
    index = next(i for i, item in enumerate(expected) if "expected_values" in item)
    expected[index] = {**expected[index], "expected_values": {"design": "W99x1", "shop": None}}
    report = run_eval.compare(conflicts, expected)
    assert len(report.value_mismatches) == 1
    assert not report.passed


def test_sample_drawings_import_without_warnings():
    assert run_eval.evaluate("csv").import_warnings == []


def test_every_detected_conflict_cites_a_source_row():
    bundle = build_snapshot(run_eval.load_files("csv"), run_eval.load_drawings())
    for conflict in run_checkers(bundle.snapshot).conflicts:
        assert conflict.sources
        assert all(source.source_ref for source in conflict.sources), conflict.title


def test_drawing_conflicts_point_at_a_place_on_a_page():
    for conflict in run_eval.evaluate("csv").check_result.conflicts:
        if conflict.rule_id.startswith("STL-"):
            drawn = [s for s in conflict.sources if s.kind in ("design_member", "shop_member")]
            assert drawn, conflict.title
            assert all(s.document and s.page and s.bbox for s in drawn), conflict.title
