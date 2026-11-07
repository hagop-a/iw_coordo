from datetime import date

from app.domain.enums import ActivityType, RelationshipType, SubmittalStatus
from app.domain.records import ActivityRecord, DependencyRecord, ProjectSnapshot, SubmittalRecord
from app.parsers.csv_importers import (
    parse_activities_csv,
    parse_dependencies_csv,
    parse_gates_csv,
    parse_procurement_csv,
    parse_submittals_csv,
)
from app.parsers.references import validate_references

ACTIVITY_HEADER = "external_id,name,party,discipline,planned_start,planned_finish,status\n"


def _activities(*rows: str):
    return parse_activities_csv((ACTIVITY_HEADER + "\n".join(rows)).encode())


def test_valid_activity_row_is_parsed_with_source_ref():
    result = _activities("A1,Pour slab,Acme,gc,2027-01-04,2027-01-08,not_started")
    assert result.ok
    record = result.records[0]
    assert record.planned_start == date(2027, 1, 4)
    assert record.party == "Acme"
    assert record.source_ref == "activities.csv:row 2"


def test_all_errors_in_a_row_are_reported_with_row_and_field():
    result = _activities(",,Acme,gc,not-a-date,2027-01-08,bogus")
    fields = {error.field for error in result.errors}
    assert fields == {"external_id", "name", "planned_start", "status"}
    assert all(error.row == 2 for error in result.errors)


def test_errors_across_rows_are_all_reported():
    result = _activities(
        "A1,One,Acme,gc,2027-01-04,2027-01-08,not_started",
        "A2,Two,Acme,gc,bad,2027-01-08,not_started",
        "A3,Three,Acme,gc,2027-01-04,bad,not_started",
    )
    assert [(error.row, error.field) for error in result.errors] == [
        (3, "planned_start"),
        (4, "planned_finish"),
    ]


def test_impossible_calendar_date_is_rejected():
    result = _activities("A1,One,Acme,gc,2027-02-29,2027-03-01,not_started")
    assert result.errors[0].field == "planned_start"


def test_leap_day_is_accepted():
    assert _activities("A1,One,Acme,gc,2028-02-29,2028-03-01,not_started").ok


def test_us_slash_date_is_accepted():
    result = _activities("A1,One,Acme,gc,3/14/2027,3/15/2027,not_started")
    assert result.records[0].planned_start == date(2027, 3, 14)


def test_finish_before_start_is_rejected():
    result = _activities("A1,One,Acme,gc,2027-01-08,2027-01-04,not_started")
    assert result.errors[0].field == "planned_finish"


def test_same_day_start_and_finish_is_allowed():
    assert _activities("A1,One,Acme,gc,2027-01-08,2027-01-08,not_started").ok


def test_duplicate_external_id_reports_the_later_row():
    result = _activities(
        "A1,One,Acme,gc,2027-01-04,2027-01-08,not_started",
        "A1,Two,Acme,gc,2027-01-04,2027-01-08,not_started",
    )
    assert result.errors[0].row == 3
    assert "duplicate" in result.errors[0].message


def test_missing_required_column_reports_on_header_row():
    result = parse_activities_csv(b"external_id,name\nA1,One\n")
    assert result.errors[0].row == 1
    assert "planned_start" in result.errors[0].message


def test_empty_file_is_reported():
    assert parse_activities_csv(b"").errors[0].message == "file is empty"


def test_extra_cells_are_rejected():
    result = _activities("A1,One,Acme,gc,2027-01-04,2027-01-08,not_started,surprise")
    assert "more cells" in result.errors[0].message


def test_blank_rows_are_ignored_and_row_numbers_stay_true():
    result = _activities(",,,,,,", "A1,One,Acme,gc,2027-01-04,2027-01-08,not_started")
    assert result.ok
    assert result.records[0].source_ref == "activities.csv:row 3"


def test_utf8_bom_and_windows_encoding_are_handled():
    assert parse_activities_csv(("﻿" + ACTIVITY_HEADER).encode()).ok
    latin = (ACTIVITY_HEADER + "A1,Café,Acme,gc,2027-01-04,2027-01-08,not_started").encode("cp1252")
    assert parse_activities_csv(latin).records[0].name == "Café"


def test_milestone_activity_type_sets_flag():
    content = "external_id,name,planned_start,planned_finish,activity_type\nM1,TCO,2027-09-01,2027-09-01,milestone\n"  # noqa: E501
    record = parse_activities_csv(content.encode()).records[0]
    assert record.is_milestone
    assert record.activity_type == ActivityType.MILESTONE


def test_dependency_defaults_and_negative_lag():
    result = parse_dependencies_csv(
        b"predecessor_id,successor_id,type,lag_days\nA1,A2,,\nA1,A3,ss,-2\n"
    )
    assert result.ok
    assert result.records[0].type == RelationshipType.FS
    assert result.records[0].lag_days == 0
    assert result.records[1].type == RelationshipType.SS
    assert result.records[1].lag_days == -2


def test_invalid_relationship_type_and_lag_are_reported():
    result = parse_dependencies_csv(b"predecessor_id,successor_id,type,lag_days\nA1,A2,XX,1.5\n")
    assert {error.field for error in result.errors} == {"type", "lag_days"}


def test_duplicate_dependency_is_rejected():
    result = parse_dependencies_csv(b"predecessor_id,successor_id,type\nA1,A2,FS\nA1,A2,FS\n")
    assert "duplicate" in result.errors[0].message
    assert result.errors[0].row == 3


def test_gates_require_both_ids():
    result = parse_gates_csv(b"gated_activity_id,gate_activity_id\nA1,\n")
    assert result.errors[0].field == "gate_activity_id"


def test_submittal_links_split_on_semicolons():
    content = b"external_id,name,status,linked_activity_ids\nS1,Duct,in_review, A1 ; A2;\n"
    record = parse_submittals_csv(content).records[0]
    assert record.linked_activity_ids == ("A1", "A2")
    assert record.status == SubmittalStatus.IN_REVIEW


def test_approved_status_requires_approved_date():
    result = parse_submittals_csv(b"external_id,name,status\nS1,Duct,approved\n")
    assert result.errors[0].field == "approved_date"


def test_approved_date_requires_approved_status():
    result = parse_submittals_csv(
        b"external_id,name,status,approved_date\nS1,Duct,in_review,2027-01-04\n"
    )
    assert result.errors[0].field == "status"


def test_procurement_requires_non_negative_whole_lead_time():
    negative = parse_procurement_csv(b"external_id,name,lead_time_days\nP1,AHU,-1\n")
    assert negative.errors[0].field == "lead_time_days"
    blank = parse_procurement_csv(b"external_id,name,lead_time_days\nP1,AHU,\n")
    assert blank.errors[0].field == "lead_time_days"


def test_zero_lead_time_is_kept():
    result = parse_procurement_csv(b"external_id,name,lead_time_days\nP1,AHU,0\n")
    assert result.ok
    assert result.records[0].lead_time_days == 0


def test_cross_file_references_report_origin_row():
    snapshot = ProjectSnapshot(
        activities=[ActivityRecord("A1", "One")],
        dependencies=[DependencyRecord("A1", "NOPE", source_ref="dependencies.csv:row 7")],
        submittals=[
            SubmittalRecord(
                "S1", "Duct", linked_activity_ids=("MISSING",), source_ref="submittals.csv:row 2"
            )
        ],
    )
    errors = validate_references(snapshot)
    assert [(error.file, error.row, error.field) for error in errors] == [
        ("dependencies.csv", 7, "successor_id"),
        ("submittals.csv", 2, "linked_activity_ids"),
    ]
