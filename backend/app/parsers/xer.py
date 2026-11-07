"""Importer for Primavera P6 XER exports.

XER is tab-delimited text: `%T` names a table, `%F` lists its fields, `%R` is a row. It has no
place for submittals, procurement, or inspection gates, which come from separate CSV files.

Field mapping assumptions (validate against a real export before relying on them):

ASSUMPTION: planned dates use TASK.target_start_date and target_end_date (P6 "Planned Start"
and "Planned Finish"), falling back to early_start_date and early_end_date.
ASSUMPTION: TT_LOE and TT_WBS tasks are summaries rather than sequenced work, so they and their
relationships are skipped with a warning.
ASSUMPTION: the responsible party is the activity code of type "RESP", then the WBS element
name, then "Unassigned". P6 has no standard party field.
ASSUMPTION: discipline and activity type are inferred from keywords in the party and task name.
ASSUMPTION: lag_hr_cnt converts to whole days by dividing by the successor calendar's
day_hr_cnt (default 8) and rounding away from zero, then is applied as calendar days.
ASSUMPTION: timestamps are truncated to dates, the precision used by every checker.
"""

import math
from dataclasses import dataclass, field
from datetime import date, datetime

from app.domain.enums import ActivityStatus, ActivityType, Discipline, RelationshipType
from app.domain.records import UNASSIGNED_PARTY, ActivityRecord, DependencyRecord
from app.parsers.csv_common import decode_text
from app.parsers.errors import RowError

_DEFAULT_HOURS_PER_DAY = 8.0
_SKIPPED_TASK_TYPES = {"TT_LOE", "TT_WBS"}
_MILESTONE_TASK_TYPES = {"TT_Mile", "TT_FinMile"}
_STATUS_MAP = {
    "TK_NotStart": ActivityStatus.NOT_STARTED,
    "TK_Active": ActivityStatus.IN_PROGRESS,
    "TK_Complete": ActivityStatus.COMPLETE,
}
_RELATIONSHIP_MAP = {
    "PR_FS": RelationshipType.FS,
    "PR_SS": RelationshipType.SS,
    "PR_FF": RelationshipType.FF,
    "PR_SF": RelationshipType.SF,
}
# Order matters: the first matching keyword wins.
_DISCIPLINE_KEYWORDS = (
    ("fire", Discipline.FIRE_PROTECTION),
    ("sprinkler", Discipline.FIRE_PROTECTION),
    ("hvac", Discipline.HVAC),
    ("mechanical", Discipline.HVAC),
    ("electric", Discipline.ELECTRICAL),
    ("plumb", Discipline.PLUMBING),
    ("struct", Discipline.STRUCTURAL),
    ("architect", Discipline.ARCHITECT),
    ("owner", Discipline.OWNER),
    ("procure", Discipline.PROCUREMENT),
    ("general contractor", Discipline.GC),
    ("gc", Discipline.GC),
    ("mep", Discipline.MEP),
)


@dataclass
class XerResult:
    project_name: str | None = None
    data_date: date | None = None
    activities: list[ActivityRecord] = field(default_factory=list)
    dependencies: list[DependencyRecord] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    warnings: list[RowError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass(frozen=True)
class _XerRow:
    line: int
    values: dict[str, str]

    def get(self, name: str) -> str:
        return self.values.get(name, "").strip()


def _read_tables(text: str, file: str, result: XerResult) -> dict[str, list[_XerRow]]:
    tables: dict[str, list[_XerRow]] = {}
    table: str | None = None
    fields: list[str] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        parts = line.rstrip("\r\n").split("\t")
        marker = parts[0]
        if marker == "%T" and len(parts) > 1:
            table = parts[1].strip()
            fields = []
            tables.setdefault(table, [])
        elif marker == "%F":
            fields = [name.strip() for name in parts[1:]]
        elif marker == "%R":
            if table is None or not fields:
                result.errors.append(RowError(file, line_number, None, "row outside a table"))
                continue
            cells = parts[1:]
            if len(cells) > len(fields):
                message = f"{table} row has {len(cells)} cells but {len(fields)} fields"
                result.errors.append(RowError(file, line_number, None, message))
                continue
            # P6 can drop trailing empty cells, so a short row is valid.
            tables[table].append(_XerRow(line_number, dict(zip(fields, cells, strict=False))))
    return tables


def _parse_date(row: _XerRow, name: str, file: str, result: XerResult) -> date | None:
    value = row.get(name)
    if not value:
        return None
    for date_format in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    result.errors.append(RowError(file, row.line, name, f"'{value}' is not a valid date"))
    return None


def _infer_discipline(party: str) -> Discipline:
    lowered = party.lower()
    for keyword, discipline in _DISCIPLINE_KEYWORDS:
        if keyword in lowered:
            return discipline
    return Discipline.OTHER


def _infer_activity_type(name: str, is_milestone: bool) -> ActivityType:
    if is_milestone:
        return ActivityType.MILESTONE
    lowered = name.lower()
    if "inspect" in lowered:
        return ActivityType.INSPECTION
    if "approv" in lowered:
        return ActivityType.APPROVAL
    if "install" in lowered:
        return ActivityType.INSTALL
    return ActivityType.TASK


def _party_lookup(tables: dict[str, list[_XerRow]]) -> dict[str, str]:
    """Map task_id to the short name of its RESP activity code."""
    resp_types = {
        row.get("actv_code_type_id")
        for row in tables.get("ACTVTYPE", [])
        if row.get("actv_code_type").upper() == "RESP"
    }
    code_names = {
        row.get("actv_code_id"): row.get("actv_code_name") or row.get("short_name")
        for row in tables.get("ACTVCODE", [])
        if row.get("actv_code_type_id") in resp_types
    }
    return {
        row.get("task_id"): code_names[row.get("actv_code_id")]
        for row in tables.get("TASKACTV", [])
        if row.get("actv_code_id") in code_names
    }


def _lag_days(hours: str, hours_per_day: float, row: _XerRow, file: str, result: XerResult) -> int:
    try:
        lag_hours = float(hours or 0)
    except ValueError:
        result.errors.append(RowError(file, row.line, "lag_hr_cnt", f"'{hours}' is not a number"))
        return 0
    days = lag_hours / hours_per_day
    return math.ceil(days) if days >= 0 else math.floor(days)


def parse_xer(content: bytes, file: str = "schedule.xer") -> XerResult:
    result = XerResult()
    tables = _read_tables(decode_text(content), file, result)

    if "TASK" not in tables:
        result.errors.append(RowError(file, 0, None, "no TASK table found; is this an XER file?"))
        return result

    projects = tables.get("PROJECT", [])
    if len(projects) > 1:
        message = f"contains {len(projects)} projects; export one project at a time"
        result.errors.append(RowError(file, 0, None, message))
        return result
    if projects:
        result.project_name = projects[0].get("proj_short_name") or None
        result.data_date = _parse_date(projects[0], "last_recalc_date", file, result)

    parties = _party_lookup(tables)
    wbs_names = {row.get("wbs_id"): row.get("wbs_name") for row in tables.get("PROJWBS", [])}
    calendar_hours: dict[str, float] = {}
    for row in tables.get("CALENDAR", []):
        try:
            calendar_hours[row.get("clndr_id")] = float(row.get("day_hr_cnt")) or 8.0
        except ValueError:
            continue

    task_codes: dict[str, str] = {}
    task_calendars: dict[str, str] = {}
    skipped_tasks: set[str] = set()
    seen_codes: set[str] = set()

    for row in tables["TASK"]:
        task_id, task_type = row.get("task_id"), row.get("task_type")
        if task_type in _SKIPPED_TASK_TYPES:
            skipped_tasks.add(task_id)
            message = f"skipped {task_type} task {row.get('task_code')}"
            result.warnings.append(RowError(file, row.line, "task_type", message))
            continue

        code, name = row.get("task_code"), row.get("task_name")
        if not code or not name:
            result.errors.append(RowError(file, row.line, None, "task_code and task_name required"))
            continue
        if code in seen_codes:
            result.errors.append(RowError(file, row.line, "task_code", f"duplicate: {code}"))
            continue
        seen_codes.add(code)

        status = _STATUS_MAP.get(row.get("status_code"))
        if status is None:
            message = f"unknown status_code '{row.get('status_code')}'"
            result.errors.append(RowError(file, row.line, "status_code", message))
            continue

        start = _parse_date(row, "target_start_date", file, result) or _parse_date(
            row, "early_start_date", file, result
        )
        finish = _parse_date(row, "target_end_date", file, result) or _parse_date(
            row, "early_end_date", file, result
        )
        is_milestone = task_type in _MILESTONE_TASK_TYPES
        if is_milestone:
            # P6 leaves one side of a start or finish milestone empty.
            start, finish = start or finish, finish or start

        party = parties.get(task_id) or wbs_names.get(row.get("wbs_id")) or UNASSIGNED_PARTY
        result.activities.append(
            ActivityRecord(
                external_id=code,
                name=name,
                party=party,
                discipline=_infer_discipline(party),
                planned_start=start,
                planned_finish=finish,
                actual_start=_parse_date(row, "act_start_date", file, result),
                actual_finish=_parse_date(row, "act_end_date", file, result),
                status=status,
                activity_type=_infer_activity_type(name, is_milestone),
                is_milestone=is_milestone,
                source_ref=f"{file}:row {row.line}",
            )
        )
        task_codes[task_id] = code
        task_calendars[task_id] = row.get("clndr_id")

    for row in tables.get("TASKPRED", []):
        successor, predecessor = row.get("task_id"), row.get("pred_task_id")
        if successor in skipped_tasks or predecessor in skipped_tasks:
            continue
        if successor not in task_codes or predecessor not in task_codes:
            # Relationships to other projects are common in real exports.
            message = f"relationship to a task outside this file ({predecessor} to {successor})"
            result.warnings.append(RowError(file, row.line, None, message))
            continue
        relationship = _RELATIONSHIP_MAP.get(row.get("pred_type"))
        if relationship is None:
            message = f"unknown pred_type '{row.get('pred_type')}'"
            result.errors.append(RowError(file, row.line, "pred_type", message))
            continue
        hours_per_day = calendar_hours.get(task_calendars[successor], _DEFAULT_HOURS_PER_DAY)
        result.dependencies.append(
            DependencyRecord(
                predecessor_id=task_codes[predecessor],
                successor_id=task_codes[successor],
                type=relationship,
                lag_days=_lag_days(row.get("lag_hr_cnt"), hours_per_day, row, file, result),
                source_ref=f"{file}:row {row.line}",
            )
        )
    return result
