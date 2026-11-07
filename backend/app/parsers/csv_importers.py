"""Importers for the generic CSV formats. Column lists are documented in the README."""

from collections.abc import Callable, Hashable
from typing import Any

from app.domain.enums import (
    ActivityStatus,
    ActivityType,
    Discipline,
    RelationshipType,
    SubmittalStatus,
)
from app.domain.records import (
    UNASSIGNED_PARTY,
    ActivityRecord,
    DependencyRecord,
    GateRecord,
    ProcurementRecord,
    SubmittalRecord,
)
from app.parsers.csv_common import Row, parse_rows
from app.parsers.errors import ParseResult, RowError


def _reject_duplicates[T](
    result: ParseResult[T], file: str, key: Callable[[T], Hashable], label: str
) -> None:
    seen: dict[Hashable, Any] = {}
    for record in result.records:
        identity = key(record)
        if identity in seen:
            source = getattr(record, "source_ref", "").rsplit("row ", 1)[-1]
            row = int(source) if source.isdigit() else 0
            result.errors.append(RowError(file, row, None, f"duplicate {label}: {identity}"))
        seen[identity] = record


def _check_order(row: Row, first, second, first_name: str, second_name: str) -> None:
    if first and second and second < first:
        row.error(second_name, f"{second} is before {first_name} {first}")


def parse_activities_csv(
    content: bytes, file: str = "activities.csv"
) -> ParseResult[ActivityRecord]:
    def build(row: Row) -> ActivityRecord:
        planned_start = row.date("planned_start")
        planned_finish = row.date("planned_finish")
        actual_start = row.date("actual_start")
        actual_finish = row.date("actual_finish")
        _check_order(row, planned_start, planned_finish, "planned_start", "planned_finish")
        _check_order(row, actual_start, actual_finish, "actual_start", "actual_finish")
        activity_type = row.choice("activity_type", ActivityType, ActivityType.TASK)
        return ActivityRecord(
            external_id=row.text("external_id", required=True) or "",
            name=row.text("name", required=True) or "",
            party=row.text("party") or UNASSIGNED_PARTY,
            discipline=row.choice("discipline", Discipline, Discipline.OTHER),
            planned_start=planned_start,
            planned_finish=planned_finish,
            actual_start=actual_start,
            actual_finish=actual_finish,
            status=row.choice("status", ActivityStatus, ActivityStatus.NOT_STARTED),
            activity_type=activity_type,
            is_milestone=row.boolean("is_milestone") or activity_type == ActivityType.MILESTONE,
            source_ref=row.source_ref,
        )

    result = parse_rows(
        content, file, ("external_id", "name", "planned_start", "planned_finish"), build
    )
    _reject_duplicates(result, file, lambda record: record.external_id, "external_id")
    return result


def parse_dependencies_csv(
    content: bytes, file: str = "dependencies.csv"
) -> ParseResult[DependencyRecord]:
    def build(row: Row) -> DependencyRecord:
        return DependencyRecord(
            predecessor_id=row.text("predecessor_id", required=True) or "",
            successor_id=row.text("successor_id", required=True) or "",
            type=_relationship_type(row),
            lag_days=row.integer("lag_days", default=0),
            source_ref=row.source_ref,
        )

    result = parse_rows(content, file, ("predecessor_id", "successor_id"), build)
    _reject_duplicates(
        result,
        file,
        lambda record: (record.predecessor_id, record.successor_id, record.type.value),
        "relationship",
    )
    return result


def _relationship_type(row: Row) -> RelationshipType:
    value = (row.text("type") or "FS").upper()
    try:
        return RelationshipType(value)
    except ValueError:
        row.error("type", f"'{value}' is not one of: FS, SS, FF, SF")
        return RelationshipType.FS


def parse_gates_csv(content: bytes, file: str = "gates.csv") -> ParseResult[GateRecord]:
    def build(row: Row) -> GateRecord:
        return GateRecord(
            gated_activity_id=row.text("gated_activity_id", required=True) or "",
            gate_activity_id=row.text("gate_activity_id", required=True) or "",
            source_ref=row.source_ref,
        )

    result = parse_rows(content, file, ("gated_activity_id", "gate_activity_id"), build)
    _reject_duplicates(
        result, file, lambda record: (record.gated_activity_id, record.gate_activity_id), "gate"
    )
    return result


def parse_submittals_csv(
    content: bytes, file: str = "submittals.csv"
) -> ParseResult[SubmittalRecord]:
    def build(row: Row) -> SubmittalRecord:
        status = row.choice("status", SubmittalStatus, SubmittalStatus.NOT_SUBMITTED)
        approved_date = row.date("approved_date")
        if status == SubmittalStatus.APPROVED and approved_date is None:
            row.error("approved_date", "is required when status is approved")
        if approved_date is not None and status != SubmittalStatus.APPROVED:
            row.error("status", f"is '{status.value}' but approved_date is set")
        return SubmittalRecord(
            external_id=row.text("external_id", required=True) or "",
            name=row.text("name", required=True) or "",
            party=row.text("party") or UNASSIGNED_PARTY,
            discipline=row.choice("discipline", Discipline, Discipline.OTHER),
            submitted_date=row.date("submitted_date"),
            required_approval_date=row.date("required_approval_date"),
            approved_date=approved_date,
            status=status,
            linked_activity_ids=row.id_list("linked_activity_ids"),
            source_ref=row.source_ref,
        )

    result = parse_rows(content, file, ("external_id", "name", "status"), build)
    _reject_duplicates(result, file, lambda record: record.external_id, "external_id")
    return result


def parse_procurement_csv(
    content: bytes, file: str = "procurement.csv"
) -> ParseResult[ProcurementRecord]:
    def build(row: Row) -> ProcurementRecord:
        return ProcurementRecord(
            external_id=row.text("external_id", required=True) or "",
            name=row.text("name", required=True) or "",
            lead_time_days=row.integer("lead_time_days", minimum=0) or 0,
            party=row.text("party") or UNASSIGNED_PARTY,
            discipline=row.choice("discipline", Discipline, Discipline.OTHER),
            linked_submittal_id=row.text("linked_submittal_id"),
            order_date=row.date("order_date"),
            expected_delivery=row.date("expected_delivery"),
            required_on_site_date=row.date("required_on_site_date"),
            install_activity_id=row.text("install_activity_id"),
            inspection_activity_id=row.text("inspection_activity_id"),
            source_ref=row.source_ref,
        )

    result = parse_rows(content, file, ("external_id", "name", "lead_time_days"), build)
    _reject_duplicates(result, file, lambda record: record.external_id, "external_id")
    return result
