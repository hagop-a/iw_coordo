from datetime import date

import pytest

from app.checkers.sequence import SequenceChecker
from app.domain.enums import ActivityStatus, RelationshipType, SubmittalStatus
from app.domain.records import (
    ActivityRecord,
    DependencyRecord,
    GateRecord,
    ProjectSnapshot,
    SubmittalRecord,
)

DATA_DATE = date(2027, 1, 4)


def activity(external_id: str, start: str | None, finish: str | None, **fields) -> ActivityRecord:
    return ActivityRecord(
        external_id,
        f"Activity {external_id}",
        planned_start=date.fromisoformat(start) if start else None,
        planned_finish=date.fromisoformat(finish) if finish else None,
        **fields,
    )


def run(**fields):
    return SequenceChecker().check(ProjectSnapshot(data_date=DATA_DATE, **fields))


def by_rule(result, rule_id: str):
    return [conflict for conflict in result.conflicts if conflict.rule_id == rule_id]


# SEQ-01: pred window 2027-03-01..03-10, succ window varies. Lag in days.
@pytest.mark.parametrize(
    ("relationship", "lag", "succ_start", "succ_finish", "expected_slip", "expected_latest"),
    [
        # FS: succ start >= pred finish + lag
        ("FS", 0, "2027-03-10", "2027-03-20", None, None),  # same day is allowed
        ("FS", 0, "2027-03-09", "2027-03-20", 1, "2027-03-09"),  # one day early
        ("FS", 3, "2027-03-13", "2027-03-20", None, None),  # exactly at the lag
        ("FS", 3, "2027-03-12", "2027-03-20", 1, "2027-03-09"),
        ("FS", -2, "2027-03-08", "2027-03-20", None, None),  # lead allows overlap
        ("FS", -2, "2027-03-07", "2027-03-20", 1, "2027-03-09"),
        # SS: succ start >= pred start + lag
        ("SS", 0, "2027-03-01", "2027-03-20", None, None),
        ("SS", 0, "2027-02-27", "2027-03-20", 2, "2027-02-27"),
        ("SS", 5, "2027-03-05", "2027-03-20", 1, "2027-02-28"),
        # FF: succ finish >= pred finish + lag
        ("FF", 0, "2027-03-01", "2027-03-10", None, None),
        ("FF", 0, "2027-03-01", "2027-03-09", 1, "2027-03-09"),
        ("FF", 2, "2027-03-01", "2027-03-11", 1, "2027-03-09"),
        # SF: succ finish >= pred start + lag
        ("SF", 0, "2027-02-01", "2027-03-01", None, None),
        ("SF", 0, "2027-02-01", "2027-02-28", 1, "2027-02-28"),
        ("SF", 4, "2027-02-01", "2027-03-04", 1, "2027-02-28"),
    ],
)
def test_logic_rule_respects_relationship_type_and_lag(
    relationship, lag, succ_start, succ_finish, expected_slip, expected_latest
):
    result = run(
        activities=[
            activity("P", "2027-03-01", "2027-03-10"),
            activity("S", succ_start, succ_finish),
        ],
        dependencies=[DependencyRecord("P", "S", RelationshipType(relationship), lag)],
    )
    conflicts = by_rule(result, "SEQ-01")
    if expected_slip is None:
        assert conflicts == []
    else:
        assert conflicts[0].slip_days == expected_slip
        assert conflicts[0].latest_feasible_date == date.fromisoformat(expected_latest)


def test_logic_slip_counts_days_across_a_leap_day():
    result = run(
        activities=[
            activity("P", "2028-02-01", "2028-03-01"),
            activity("S", "2028-02-28", "2028-03-10"),
        ],
        dependencies=[DependencyRecord("P", "S")],
    )
    assert by_rule(result, "SEQ-01")[0].slip_days == 2


def test_logic_slip_counts_days_across_a_year_boundary():
    result = run(
        activities=[
            activity("P", "2026-12-01", "2027-01-02"),
            activity("S", "2026-12-30", "2027-02-01"),
        ],
        dependencies=[DependencyRecord("P", "S")],
    )
    assert by_rule(result, "SEQ-01")[0].slip_days == 3


def test_actual_dates_override_planned_dates():
    ontime_on_paper = activity("P", "2027-03-01", "2027-03-10", actual_finish=date(2027, 3, 15))
    result = run(
        activities=[ontime_on_paper, activity("S", "2027-03-11", "2027-03-20")],
        dependencies=[DependencyRecord("P", "S")],
    )
    assert by_rule(result, "SEQ-01")[0].slip_days == 4


def test_finished_predecessor_only_offers_moving_the_successor():
    done = activity("P", "2027-03-01", "2027-03-10", status=ActivityStatus.COMPLETE)
    result = run(
        activities=[done, activity("S", "2027-03-05", "2027-03-20")],
        dependencies=[DependencyRecord("P", "S")],
    )
    assert by_rule(result, "SEQ-01")[0].blocking_action.startswith("Move the start")


def test_conflict_between_two_complete_activities_is_suppressed():
    complete = {"status": ActivityStatus.COMPLETE}
    result = run(
        activities=[
            activity("P", "2026-03-01", "2026-03-10", **complete),
            activity("S", "2026-03-05", "2026-03-20", **complete),
        ],
        dependencies=[DependencyRecord("P", "S")],
    )
    assert result.conflicts == []


def test_conflict_cites_activities_and_the_relationship_row():
    result = run(
        activities=[
            activity("P", "2027-03-01", "2027-03-10", source_ref="a.csv:row 2"),
            activity("S", "2027-03-05", "2027-03-20", source_ref="a.csv:row 3"),
        ],
        dependencies=[DependencyRecord("P", "S", source_ref="d.csv:row 2")],
    )
    sources = by_rule(result, "SEQ-01")[0].sources
    assert [(s.kind, s.source_ref) for s in sources] == [
        ("activity", "a.csv:row 2"),
        ("activity", "a.csv:row 3"),
        ("dependency", "d.csv:row 2"),
    ]


def test_missing_dates_are_reported_as_skipped_not_clean():
    result = run(
        activities=[activity("P", None, None), activity("S", "2027-03-05", "2027-03-20")],
        dependencies=[DependencyRecord("P", "S")],
    )
    assert result.conflicts == []
    assert [(s.rule_id, s.item_id) for s in result.skipped] == [("SEQ-01", "P->S")]


# SEQ-02
def submittal(**fields) -> SubmittalRecord:
    return SubmittalRecord("SUB", "Duct shop drawings", linked_activity_ids=("A",), **fields)


def test_start_before_actual_approval_is_flagged():
    result = run(
        activities=[activity("A", "2027-03-05", "2027-03-20")],
        submittals=[submittal(status=SubmittalStatus.APPROVED, approved_date=date(2027, 3, 8))],
    )
    conflict = by_rule(result, "SEQ-02")[0]
    assert conflict.slip_days == 3
    assert conflict.latest_feasible_date == date(2027, 3, 5)


def test_start_on_approval_day_is_allowed():
    result = run(
        activities=[activity("A", "2027-03-08", "2027-03-20")],
        submittals=[submittal(status=SubmittalStatus.APPROVED, approved_date=date(2027, 3, 8))],
    )
    assert by_rule(result, "SEQ-02") == []


def test_unapproved_submittal_uses_required_approval_date():
    result = run(
        activities=[activity("A", "2027-03-05", "2027-03-20")],
        submittals=[
            submittal(status=SubmittalStatus.IN_REVIEW, required_approval_date=date(2027, 3, 10))
        ],
    )
    assert by_rule(result, "SEQ-02")[0].slip_days == 5


def test_unapproved_submittal_on_required_date_boundary_is_allowed():
    result = run(
        activities=[activity("A", "2027-03-10", "2027-03-20")],
        submittals=[
            submittal(status=SubmittalStatus.IN_REVIEW, required_approval_date=date(2027, 3, 10))
        ],
    )
    assert by_rule(result, "SEQ-02") == []


def test_overdue_approval_cannot_be_earlier_than_the_data_date():
    # Required date passed before the data date, and the activity already started.
    started = activity("A", "2027-01-02", "2027-03-20", actual_start=date(2027, 1, 2))
    result = run(
        activities=[started],
        submittals=[
            submittal(status=SubmittalStatus.IN_REVIEW, required_approval_date=date(2026, 12, 1))
        ],
    )
    conflict = by_rule(result, "SEQ-02")[0]
    assert conflict.slip_days == 2  # data date 2027-01-04 minus start 2027-01-02
    assert "already past" in conflict.blocking_action


def test_rejected_submittal_is_treated_as_not_approved():
    result = run(
        activities=[activity("A", "2027-03-05", "2027-03-20")],
        submittals=[
            submittal(status=SubmittalStatus.REJECTED, required_approval_date=date(2027, 3, 6))
        ],
    )
    assert by_rule(result, "SEQ-02")[0].slip_days == 1


def test_complete_work_without_approval_is_still_flagged():
    result = run(
        activities=[activity("A", "2026-12-01", "2026-12-20", status=ActivityStatus.COMPLETE)],
        submittals=[
            submittal(status=SubmittalStatus.IN_REVIEW, required_approval_date=date(2026, 12, 15))
        ],
    )
    assert by_rule(result, "SEQ-02")


def test_complete_work_with_late_approval_is_suppressed():
    result = run(
        activities=[activity("A", "2026-12-01", "2026-12-20", status=ActivityStatus.COMPLETE)],
        submittals=[submittal(status=SubmittalStatus.APPROVED, approved_date=date(2026, 12, 15))],
    )
    assert by_rule(result, "SEQ-02") == []


def test_one_submittal_flags_each_linked_activity_separately():
    result = run(
        activities=[
            activity("A", "2027-03-05", "2027-03-20"),
            activity("B", "2027-03-06", "2027-03-20"),
        ],
        submittals=[
            SubmittalRecord(
                "SUB",
                "Duct",
                required_approval_date=date(2027, 3, 8),
                linked_activity_ids=("A", "B"),
            )
        ],
    )
    assert sorted(c.slip_days for c in by_rule(result, "SEQ-02")) == [2, 3]


def test_submittal_with_no_dates_at_all_is_skipped():
    result = ProjectSnapshot(
        activities=[activity("A", "2027-03-05", "2027-03-20")], submittals=[submittal()]
    )
    outcome = SequenceChecker().check(result)
    assert outcome.conflicts == []
    assert outcome.skipped[0].rule_id == "SEQ-02"


# SEQ-03
def test_work_starting_before_its_gate_finishes_is_flagged():
    result = run(
        activities=[
            activity("INSP", "2027-03-01", "2027-03-10"),
            activity("CEIL", "2027-03-08", "2027-03-20"),
        ],
        gates=[GateRecord("CEIL", "INSP", "gates.csv:row 2")],
    )
    conflict = by_rule(result, "SEQ-03")[0]
    assert conflict.slip_days == 2
    assert conflict.latest_feasible_date == date(2027, 3, 8)
    assert conflict.sources[-1].source_ref == "gates.csv:row 2"


def test_work_starting_the_day_the_gate_finishes_is_allowed():
    result = run(
        activities=[
            activity("INSP", "2027-03-01", "2027-03-10"),
            activity("CEIL", "2027-03-10", "2027-03-20"),
        ],
        gates=[GateRecord("CEIL", "INSP")],
    )
    assert by_rule(result, "SEQ-03") == []


def test_install_followed_by_its_inspection_is_not_a_conflict():
    """Installing and then inspecting is the normal order, and no gate says otherwise."""
    result = run(
        activities=[
            activity("INST", "2027-03-01", "2027-03-10"),
            activity("INSP", "2027-03-11", "2027-03-12"),
        ],
        dependencies=[DependencyRecord("INST", "INSP")],
    )
    assert result.conflicts == []


def test_gate_finishing_after_covered_work_completed_is_flagged():
    result = run(
        activities=[
            activity("INSP", "2027-03-01", "2027-03-10"),
            activity("CEIL", "2027-02-01", "2027-02-20", status=ActivityStatus.COMPLETE),
        ],
        gates=[GateRecord("CEIL", "INSP")],
    )
    assert by_rule(result, "SEQ-03")


def test_gate_conflict_with_both_complete_is_suppressed():
    complete = {"status": ActivityStatus.COMPLETE}
    result = run(
        activities=[
            activity("INSP", "2026-03-01", "2026-03-10", **complete),
            activity("CEIL", "2026-03-08", "2026-03-20", **complete),
        ],
        gates=[GateRecord("CEIL", "INSP")],
    )
    assert result.conflicts == []


def test_gate_with_missing_dates_is_skipped():
    result = run(
        activities=[activity("INSP", None, None), activity("CEIL", "2027-03-10", "2027-03-20")],
        gates=[GateRecord("CEIL", "INSP")],
    )
    assert result.skipped[0].rule_id == "SEQ-03"


# SEQ-04
def test_cycle_is_reported_once_with_all_members_and_links():
    result = run(
        activities=[activity(i, "2027-03-01", "2027-03-05") for i in "ABC"],
        dependencies=[
            DependencyRecord("A", "B"),
            DependencyRecord("B", "C"),
            DependencyRecord("C", "A"),
        ],
    )
    conflict = by_rule(result, "SEQ-04")[0]
    assert len(by_rule(result, "SEQ-04")) == 1
    assert conflict.facts["members"] == ["A", "B", "C"]
    assert len(conflict.facts["links"]) == 3
    assert conflict.slip_days is None


def test_links_inside_a_cycle_do_not_also_raise_logic_conflicts():
    result = run(
        activities=[
            activity("A", "2027-03-01", "2027-03-05"),
            activity("B", "2027-03-01", "2027-03-05"),
        ],
        dependencies=[DependencyRecord("A", "B"), DependencyRecord("B", "A")],
    )
    assert by_rule(result, "SEQ-01") == []


def test_link_leaving_a_cycle_is_still_checked():
    result = run(
        activities=[
            activity("A", "2027-03-01", "2027-03-05"),
            activity("B", "2027-03-06", "2027-03-10"),
            activity("OUT", "2027-03-01", "2027-03-20"),
        ],
        dependencies=[
            DependencyRecord("A", "B"),
            DependencyRecord("B", "A"),
            DependencyRecord("B", "OUT"),
        ],
    )
    assert by_rule(result, "SEQ-01")[0].slip_days == 9


def test_self_reference_is_a_cycle():
    result = run(
        activities=[activity("A", "2027-03-01", "2027-03-05")],
        dependencies=[DependencyRecord("A", "A")],
    )
    assert by_rule(result, "SEQ-04")[0].facts["members"] == ["A"]


def test_separate_loops_are_separate_conflicts():
    result = run(
        activities=[activity(i, "2027-03-01", "2027-03-05") for i in "ABCD"],
        dependencies=[
            DependencyRecord("A", "B"),
            DependencyRecord("B", "A"),
            DependencyRecord("C", "D"),
            DependencyRecord("D", "C"),
        ],
    )
    assert len(by_rule(result, "SEQ-04")) == 2


def test_diamond_without_a_loop_is_not_a_cycle():
    result = run(
        activities=[
            activity("A", "2027-03-01", "2027-03-02"),
            activity("B", "2027-03-03", "2027-03-04"),
            activity("C", "2027-03-03", "2027-03-04"),
            activity("D", "2027-03-05", "2027-03-06"),
        ],
        dependencies=[
            DependencyRecord("A", "B"),
            DependencyRecord("A", "C"),
            DependencyRecord("B", "D"),
            DependencyRecord("C", "D"),
        ],
    )
    assert result.conflicts == []
