from dataclasses import replace
from datetime import date

from app.domain.enums import ActivityStatus, ActivityType, Discipline, RelationshipType
from app.parsers.csv_importers import parse_activities_csv, parse_dependencies_csv
from app.parsers.xer import parse_xer

TASK_FIELDS = (
    "task_id",
    "proj_id",
    "wbs_id",
    "clndr_id",
    "task_code",
    "task_name",
    "task_type",
    "status_code",
    "target_start_date",
    "target_end_date",
    "early_start_date",
    "early_end_date",
    "act_start_date",
    "act_end_date",
)


def _table(name: str, fields: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    lines = [f"%T\t{name}", "%F\t" + "\t".join(fields)]
    lines += ["%R\t" + "\t".join(row) for row in rows]
    return lines


def _xer(
    tasks: list[tuple[str, ...]], preds: list[tuple[str, ...]] | None = None, **extra
) -> bytes:
    lines = ["ERMHDR\t21.12\t2027-01-04"]
    lines += _table(
        "PROJECT", ("proj_id", "proj_short_name", "last_recalc_date"),
        extra.get("projects", [("1", "DEMO", "2027-01-04 08:00")]),
    )  # fmt: skip
    lines += _table("CALENDAR", ("clndr_id", "day_hr_cnt"), [("7", "8"), ("9", "10")])
    lines += _table("PROJWBS", ("wbs_id", "wbs_name"), [("20", "Electrical Contractor")])
    lines += _table("ACTVTYPE", ("actv_code_type_id", "actv_code_type"), [("3", "RESP")])
    lines += _table(
        "ACTVCODE", ("actv_code_id", "actv_code_type_id", "short_name", "actv_code_name"),
        [("30", "3", "HVAC", "Northwind Mechanical HVAC")],
    )  # fmt: skip
    lines += _table(
        "TASKACTV", ("task_id", "actv_code_type_id", "actv_code_id"), extra.get("task_codes", [])
    )
    lines += _table("TASK", TASK_FIELDS, tasks)
    lines += _table(
        "TASKPRED", ("task_pred_id", "task_id", "pred_task_id", "pred_type", "lag_hr_cnt"),
        preds or [],
    )  # fmt: skip
    lines.append("%E")
    return "\r\n".join(lines).encode("cp1252")


def _task(task_id: str, code: str, **overrides) -> tuple[str, ...]:
    values = {
        "task_id": task_id,
        "proj_id": "1",
        "wbs_id": "20",
        "clndr_id": "7",
        "task_code": code,
        "task_name": f"Task {code}",
        "task_type": "TT_Task",
        "status_code": "TK_NotStart",
        "target_start_date": "2027-01-04 08:00",
        "target_end_date": "2027-01-08 17:00",
        "early_start_date": "",
        "early_end_date": "",
        "act_start_date": "",
        "act_end_date": "",
    } | overrides
    return tuple(values[name] for name in TASK_FIELDS)


def test_task_fields_and_project_data_date_are_mapped():
    result = parse_xer(
        _xer([_task("1", "A100", status_code="TK_Active", act_start_date="2027-01-05 08:00")])
    )  # noqa: E501
    assert result.ok
    assert result.data_date == date(2027, 1, 4)
    assert result.project_name == "DEMO"
    activity = result.activities[0]
    assert activity.external_id == "A100"
    assert activity.planned_start == date(2027, 1, 4)
    assert activity.planned_finish == date(2027, 1, 8)
    assert activity.actual_start == date(2027, 1, 5)
    assert activity.status == ActivityStatus.IN_PROGRESS


def test_early_dates_are_the_fallback_for_missing_target_dates():
    task = _task("1", "A", target_start_date="", target_end_date="",
                 early_start_date="2027-02-01 08:00", early_end_date="2027-02-02 17:00")  # fmt: skip
    activity = parse_xer(_xer([task])).activities[0]
    assert activity.planned_start == date(2027, 2, 1)
    assert activity.planned_finish == date(2027, 2, 2)


def test_finish_milestone_fills_its_missing_start():
    task = _task("1", "M1", task_type="TT_FinMile", task_name="Substantial Completion",
                 target_start_date="", target_end_date="2027-09-01 17:00")  # fmt: skip
    activity = parse_xer(_xer([task])).activities[0]
    assert activity.is_milestone
    assert activity.activity_type == ActivityType.MILESTONE
    assert activity.planned_start == activity.planned_finish == date(2027, 9, 1)


def test_party_prefers_resp_code_then_wbs_then_unassigned():
    tasks = [_task("1", "A"), _task("2", "B"), _task("3", "C", wbs_id="99")]
    result = parse_xer(_xer(tasks, task_codes=[("1", "3", "30")]))
    assert [activity.party for activity in result.activities] == [
        "Northwind Mechanical HVAC",
        "Electrical Contractor",
        "Unassigned",
    ]
    assert result.activities[0].discipline == Discipline.HVAC
    assert result.activities[1].discipline == Discipline.ELECTRICAL
    assert result.activities[2].discipline == Discipline.OTHER


def test_relationship_types_and_lag_conversion_use_successor_calendar():
    tasks = [_task("1", "A"), _task("2", "B", clndr_id="9"), _task("3", "C")]
    preds = [
        ("10", "2", "1", "PR_SS", "20"),  # 20h on a 10h calendar is 2 days
        ("11", "3", "1", "PR_FF", "12"),  # 12h on an 8h calendar rounds up to 2 days
        ("12", "3", "2", "PR_SF", "-12"),  # leads round away from zero too
    ]
    deps = parse_xer(_xer(tasks, preds)).dependencies
    assert [(dep.predecessor_id, dep.successor_id, dep.type, dep.lag_days) for dep in deps] == [
        ("A", "B", RelationshipType.SS, 2),
        ("A", "C", RelationshipType.FF, 2),
        ("B", "C", RelationshipType.SF, -2),
    ]


def test_loe_tasks_and_their_relationships_are_skipped_with_a_warning():
    tasks = [_task("1", "A"), _task("2", "LOE1", task_type="TT_LOE")]
    result = parse_xer(_xer(tasks, [("10", "2", "1", "PR_FS", "0")]))
    assert result.ok
    assert [activity.external_id for activity in result.activities] == ["A"]
    assert result.dependencies == []
    assert "TT_LOE" in result.warnings[0].message


def test_relationship_to_external_task_is_a_warning():
    result = parse_xer(_xer([_task("1", "A")], [("10", "1", "999", "PR_FS", "0")]))
    assert result.ok
    assert "outside this file" in result.warnings[0].message


def test_row_errors_report_the_file_line():
    result = parse_xer(_xer([_task("1", "A", status_code="TK_Bogus")]))
    assert result.errors[0].field == "status_code"
    assert result.errors[0].row > 1


def test_bad_date_and_bad_pred_type_are_errors():
    tasks = [_task("1", "A", act_end_date="soon"), _task("2", "B")]
    result = parse_xer(_xer(tasks, [("10", "2", "1", "PR_XX", "0")]))
    assert {error.field for error in result.errors} == {"act_end_date", "pred_type"}


def test_duplicate_task_code_is_an_error():
    result = parse_xer(_xer([_task("1", "A"), _task("2", "A")]))
    assert "duplicate" in result.errors[0].message


def test_multiple_projects_are_rejected():
    projects = [("1", "ONE", "2027-01-04 08:00"), ("2", "TWO", "2027-01-04 08:00")]
    result = parse_xer(_xer([_task("1", "A")], projects=projects))
    assert "export one project" in result.errors[0].message


def test_non_xer_content_is_rejected():
    assert "no TASK table" in parse_xer(b"hello,world\n").errors[0].message


def test_xer_and_csv_produce_the_same_schedule():
    tasks = [
        _task("1", "A100", task_name="Install ductwork"),
        _task("2", "A200", task_name="Inspect ductwork",
              target_start_date="2027-01-11 08:00", target_end_date="2027-01-12 17:00"),
    ]  # fmt: skip
    xer = parse_xer(
        _xer(
            tasks,
            [("10", "2", "1", "PR_FS", "16")],
            task_codes=[("1", "3", "30"), ("2", "3", "30")],
        )
    )  # noqa: E501
    csv_activities = parse_activities_csv(
        b"external_id,name,party,discipline,planned_start,planned_finish,status,activity_type\n"
        b"A100,Install ductwork,Northwind Mechanical HVAC,hvac,2027-01-04,2027-01-08,not_started,install\n"
        b"A200,Inspect ductwork,Northwind Mechanical HVAC,hvac,2027-01-11,2027-01-12,not_started,inspection\n"
    )  # fmt: skip
    csv_dependencies = parse_dependencies_csv(
        b"predecessor_id,successor_id,type,lag_days\nA100,A200,FS,2\n"
    )

    def strip(record):
        return replace(record, source_ref="")

    assert [strip(r) for r in xer.activities] == [strip(r) for r in csv_activities.records]
    assert [strip(r) for r in xer.dependencies] == [strip(r) for r in csv_dependencies.records]
