from datetime import date

from app.domain.enums import ActivityStatus, RelationshipType
from app.domain.records import ActivityRecord, DependencyRecord, ProjectSnapshot
from app.impact.network import downstream_activities, total_float


def d(value: str) -> date:
    return date.fromisoformat(value)


def activity(activity_id: str, start: str, finish: str, **fields) -> ActivityRecord:
    return ActivityRecord(
        activity_id, activity_id, planned_start=d(start), planned_finish=d(finish), **fields
    )


def link(a: str, b: str, kind: RelationshipType = RelationshipType.FS, lag: int = 0):
    return DependencyRecord(a, b, kind, lag)


def snapshot(activities, dependencies):
    return ProjectSnapshot(activities=activities, dependencies=dependencies)


def test_float_is_the_gap_before_the_successor():
    floats = total_float(
        snapshot(
            [activity("A", "2027-01-01", "2027-01-05"), activity("B", "2027-01-10", "2027-01-20")],
            [link("A", "B")],
        )
    )
    assert floats["A"].total_float_days == 5
    assert floats["B"].total_float_days == 0
    assert floats["B"].critical and not floats["A"].critical


def test_lag_and_relationship_types():
    acts = [activity("A", "2027-01-01", "2027-01-11"), activity("B", "2027-01-05", "2027-01-20")]
    ss = total_float(snapshot(acts, [link("A", "B", RelationshipType.SS, 2)]))
    assert ss["A"].late_start == d("2027-01-03")  # B starts Jan 5, less a 2-day lag.
    ff = total_float(snapshot(acts, [link("A", "B", RelationshipType.FF, 3)]))
    assert ff["A"].late_finish == d("2027-01-17")
    sf = total_float(snapshot(acts, [link("A", "B", RelationshipType.SF)]))
    # SF allows A to finish as late as Jan 30, but nothing may pass the Jan 20 project finish.
    assert sf["A"].late_finish == d("2027-01-20")
    assert sf["A"].total_float_days == 9


def test_broken_logic_gives_negative_float():
    floats = total_float(
        snapshot(
            [activity("A", "2027-01-01", "2027-01-10"), activity("B", "2027-01-04", "2027-01-20")],
            [link("A", "B")],
        )
    )
    assert floats["A"].total_float_days == -6


def test_loops_are_ignored_and_complete_work_has_no_float():
    floats = total_float(
        snapshot(
            [
                activity("A", "2027-01-01", "2027-01-05", status=ActivityStatus.COMPLETE),
                activity("B", "2027-01-06", "2027-01-10"),
                activity("C", "2027-01-11", "2027-01-15"),
            ],
            [link("A", "B"), link("B", "C"), link("C", "B")],
        )
    )
    assert "A" not in floats
    assert floats["C"].total_float_days == 0


def test_downstream_activities_in_schedule_order():
    acts = [
        activity("A", "2027-01-01", "2027-01-05"),
        activity("B", "2027-01-20", "2027-01-25"),
        activity("C", "2027-01-06", "2027-01-10"),
        activity("D", "2027-01-01", "2027-01-02"),
    ]
    found = downstream_activities(snapshot(acts, [link("A", "C"), link("C", "B")]), {"A"})
    assert found == ["C", "B"]
