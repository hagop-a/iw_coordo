from dataclasses import replace
from datetime import date

from app.checkers.base import DetectedConflict, SourceRecord
from app.checkers.procurement import ProcurementChecker
from app.checkers.registry import run_checkers
from app.checkers.severity import classify_severity
from app.domain.enums import ActivityStatus, ConflictType, Severity, SubmittalStatus
from app.domain.records import ActivityRecord, ProcurementRecord, ProjectSnapshot, SubmittalRecord

DATA_DATE = date(2027, 1, 4)


def d(value: str) -> date:
    return date.fromisoformat(value)


def item(**fields) -> ProcurementRecord:
    return ProcurementRecord("P1", "Switchgear", fields.pop("lead_time_days", 100), **fields)


def run(*items, data_date=DATA_DATE, **fields):
    return ProcurementChecker().check(
        ProjectSnapshot(data_date=data_date, procurement=list(items), **fields)
    )


def by_rule(result, rule_id: str):
    return [conflict for conflict in result.conflicts if conflict.rule_id == rule_id]


# PROC-01
def test_order_arriving_exactly_on_required_date_is_allowed():
    result = run(item(order_date=d("2027-01-10"), required_on_site_date=d("2027-04-20")))
    assert by_rule(result, "PROC-01") == []


def test_order_arriving_one_day_late_is_flagged_with_latest_order_date():
    conflict = by_rule(
        run(item(order_date=d("2027-01-11"), required_on_site_date=d("2027-04-20"))), "PROC-01"
    )[0]
    assert conflict.slip_days == 1
    assert conflict.latest_feasible_date == d("2027-01-10")
    assert conflict.facts["projected_arrival"] == "2027-04-21"


def test_lead_time_across_a_leap_day():
    on_time = item(
        lead_time_days=30, order_date=d("2028-01-30"), required_on_site_date=d("2028-02-29")
    )
    assert by_rule(run(on_time), "PROC-01") == []
    late = replace(on_time, order_date=d("2028-01-31"))
    assert by_rule(run(late), "PROC-01")[0].slip_days == 1


def test_lead_time_in_a_non_leap_year_differs_by_a_day():
    late = item(
        lead_time_days=30, order_date=d("2027-01-30"), required_on_site_date=d("2027-02-28")
    )
    assert by_rule(run(late), "PROC-01")[0].slip_days == 1


def test_lead_time_across_a_year_boundary():
    conflict = by_rule(
        run(
            item(
                lead_time_days=30, order_date=d("2026-12-15"), required_on_site_date=d("2027-01-10")
            )
        ),
        "PROC-01",
    )[0]
    assert conflict.slip_days == 4
    assert conflict.latest_feasible_date == d("2026-12-11")


def test_zero_lead_time_on_the_required_date_is_allowed():
    assert (
        by_rule(
            run(
                item(
                    lead_time_days=0,
                    order_date=d("2027-03-01"),
                    required_on_site_date=d("2027-03-01"),
                )
            ),
            "PROC-01",
        )
        == []
    )


def test_unordered_item_uses_the_data_date():
    conflict = by_rule(run(item(required_on_site_date=d("2027-03-01"))), "PROC-01")[0]
    assert conflict.facts["order_date"] is None
    assert conflict.facts["order_date_used"] == "2027-01-04"
    assert conflict.slip_days == 44
    assert "already past" in conflict.blocking_action


def test_unordered_item_with_time_to_spare_is_clean():
    assert by_rule(run(item(required_on_site_date=d("2027-12-01"))), "PROC-01") == []


def test_missing_required_date_is_reported_as_skipped():
    result = run(item(order_date=d("2027-01-10")))
    assert result.conflicts == []
    assert ("PROC-01", "P1") in [(s.rule_id, s.item_id) for s in result.skipped]


def test_missing_order_and_data_date_is_reported_as_skipped():
    result = run(item(required_on_site_date=d("2027-03-01")), data_date=None)
    assert result.skipped[0].reason == "missing order date"


# PROC-02
def submittal(**fields) -> SubmittalRecord:
    return SubmittalRecord("SUB", "Switchgear shop drawings", **fields)


LINKED = {
    "linked_submittal_id": "SUB",
    "required_on_site_date": d("2027-07-01"),
    "order_date": d("2027-01-05"),
}
# Latest order date is 2027-07-01 minus 100 days: 2027-03-23.


def test_approval_on_the_latest_order_date_is_allowed():
    result = run(
        item(**LINKED),
        submittals=[submittal(status=SubmittalStatus.APPROVED, approved_date=d("2027-03-23"))],
    )
    assert by_rule(result, "PROC-02") == []


def test_approval_one_day_after_the_latest_order_date_is_flagged():
    result = run(
        item(**LINKED),
        submittals=[submittal(status=SubmittalStatus.APPROVED, approved_date=d("2027-03-24"))],
    )
    conflict = by_rule(result, "PROC-02")[0]
    assert conflict.slip_days == 1
    assert conflict.latest_feasible_date == d("2027-03-23")
    assert "by 2027-03-23" in conflict.blocking_action


def test_unapproved_submittal_uses_its_required_date_for_procurement():
    result = run(
        item(**LINKED),
        submittals=[
            submittal(status=SubmittalStatus.IN_REVIEW, required_approval_date=d("2027-04-02"))
        ],
    )
    assert by_rule(result, "PROC-02")[0].slip_days == 10


def test_overdue_submittal_is_measured_from_the_data_date():
    tight = {**LINKED, "required_on_site_date": d("2027-03-01")}
    result = run(
        item(**tight),
        submittals=[
            submittal(status=SubmittalStatus.IN_REVIEW, required_approval_date=d("2026-11-01"))
        ],
    )
    assert by_rule(result, "PROC-02")[0].facts["effective_approval_date"] == "2027-01-04"


def test_item_without_a_submittal_skips_the_rule_silently():
    assert (
        by_rule(
            run(item(order_date=d("2027-01-05"), required_on_site_date=d("2027-12-01"))), "PROC-02"
        )
        == []
    )


def test_submittal_with_no_dates_is_reported_as_skipped():
    result = run(item(**LINKED), submittals=[submittal()], data_date=None)
    assert ("PROC-02", "P1") in [(s.rule_id, s.item_id) for s in result.skipped]


# PROC-03
def install(start="2027-05-01", **fields) -> ActivityRecord:
    return ActivityRecord(
        "INST",
        "Install switchgear",
        planned_start=d(start),
        planned_finish=d("2027-06-01"),
        **fields,
    )


def test_delivery_on_install_start_is_allowed():
    result = run(
        item(install_activity_id="INST", expected_delivery=d("2027-05-01")), activities=[install()]
    )
    assert by_rule(result, "PROC-03") == []


def test_delivery_after_install_start_is_flagged():
    result = run(
        item(install_activity_id="INST", expected_delivery=d("2027-05-04")), activities=[install()]
    )
    conflict = by_rule(result, "PROC-03")[0]
    assert conflict.slip_days == 3
    assert conflict.latest_feasible_date == d("2027-05-01")
    assert "2027-05-04 or later" in conflict.blocking_action


def test_delivery_falls_back_to_order_date_plus_lead_time():
    result = run(
        item(install_activity_id="INST", order_date=d("2027-02-01")), activities=[install()]
    )
    assert by_rule(result, "PROC-03")[0].facts["delivery_date_used"] == "2027-05-12"


def test_actual_install_start_overrides_planned():
    started = install(actual_start=d("2027-04-20"), status=ActivityStatus.IN_PROGRESS)
    result = run(
        item(install_activity_id="INST", expected_delivery=d("2027-05-01")), activities=[started]
    )
    assert by_rule(result, "PROC-03")[0].slip_days == 11


def test_completed_install_is_not_flagged():
    done = install(status=ActivityStatus.COMPLETE)
    assert (
        by_rule(
            run(
                item(install_activity_id="INST", expected_delivery=d("2027-09-01")),
                activities=[done],
            ),
            "PROC-03",
        )
        == []
    )


def test_no_delivery_or_order_date_is_reported_as_skipped():
    result = run(item(install_activity_id="INST"), activities=[install()])
    assert ("PROC-03", "P1") in [(s.rule_id, s.item_id) for s in result.skipped]


def test_one_item_can_break_all_three_rules():
    result = run(
        item(
            order_date=d("2027-04-01"),
            required_on_site_date=d("2027-05-01"),
            expected_delivery=d("2027-07-10"),
            install_activity_id="INST",
            linked_submittal_id="SUB",
        ),
        activities=[install()],
        submittals=[
            submittal(status=SubmittalStatus.IN_REVIEW, required_approval_date=d("2027-03-30"))
        ],
    )
    assert sorted(c.rule_id for c in result.conflicts) == ["PROC-01", "PROC-02", "PROC-03"]


# Severity, identity, and determinism
def test_severity_thresholds():
    expected = {1: Severity.LOW, 4: Severity.LOW, 5: Severity.MEDIUM, 13: Severity.MEDIUM,
                14: Severity.HIGH, 29: Severity.HIGH, 30: Severity.CRITICAL}  # fmt: skip
    for slip, severity in expected.items():
        assert classify_severity("PROC-01", slip) == severity


def test_cycles_and_milestone_hits_are_critical():
    assert classify_severity("SEQ-04", None) == Severity.CRITICAL
    assert classify_severity("SEQ-01", 1, hits_milestone=True) == Severity.CRITICAL


def _conflict(**fields) -> DetectedConflict:
    defaults = {
        "type": ConflictType.SEQUENCE,
        "rule_id": "SEQ-01",
        "title": "t",
        "sources": (SourceRecord("activity", "A"), SourceRecord("activity", "B")),
    }
    return DetectedConflict(**(defaults | fields))


def test_fingerprint_ignores_dates_and_source_order():
    moved = _conflict(
        sources=(SourceRecord("activity", "B"), SourceRecord("activity", "A")), slip_days=9
    )
    assert moved.fingerprint == _conflict().fingerprint


def test_fingerprint_differs_by_rule_and_records():
    assert _conflict(rule_id="SEQ-02").fingerprint != _conflict().fingerprint
    assert (
        _conflict(sources=(SourceRecord("activity", "A"),)).fingerprint != _conflict().fingerprint
    )


def test_evidence_hash_changes_when_facts_change():
    assert _conflict(facts={"x": 1}).evidence_hash != _conflict(facts={"x": 2}).evidence_hash


def test_registry_output_is_repeatable_and_sorted():
    snapshot = ProjectSnapshot(
        data_date=DATA_DATE,
        activities=[install()],
        procurement=[item(order_date=d("2027-04-01"), required_on_site_date=d("2027-05-01"),
                          expected_delivery=d("2027-07-10"), install_activity_id="INST")],
    )  # fmt: skip
    first, second = run_checkers(snapshot), run_checkers(snapshot)
    assert first.conflicts == second.conflicts
    assert [c.rule_id for c in first.conflicts] == ["PROC-01", "PROC-03"]
