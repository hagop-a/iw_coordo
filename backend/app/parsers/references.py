"""Cross-file validation. Runs once all files are present, because upload order is not fixed."""

from app.domain.records import ProjectSnapshot
from app.parsers.errors import RowError


def _location(source_ref: str, fallback_file: str) -> tuple[str, int]:
    file, _, row = source_ref.partition(":row ")
    return (file or fallback_file, int(row) if row.isdigit() else 0)


def validate_references(snapshot: ProjectSnapshot) -> list[RowError]:
    activities = {activity.external_id for activity in snapshot.activities}
    submittals = {submittal.external_id for submittal in snapshot.submittals}
    errors: list[RowError] = []

    def require(source_ref: str, fallback: str, field: str, value: str, known: set[str], kind: str):
        if value not in known:
            file, row = _location(source_ref, fallback)
            errors.append(RowError(file, row, field, f"unknown {kind} '{value}'"))

    for dep in snapshot.dependencies:
        for name, value in (
            ("predecessor_id", dep.predecessor_id),
            ("successor_id", dep.successor_id),
        ):
            require(dep.source_ref, "dependencies.csv", name, value, activities, "activity")
    for gate in snapshot.gates:
        for name, value in (
            ("gated_activity_id", gate.gated_activity_id),
            ("gate_activity_id", gate.gate_activity_id),
        ):
            require(gate.source_ref, "gates.csv", name, value, activities, "activity")
    for submittal in snapshot.submittals:
        for value in submittal.linked_activity_ids:
            field = "linked_activity_ids"
            require(submittal.source_ref, "submittals.csv", field, value, activities, "activity")
    for item in snapshot.procurement:
        if item.linked_submittal_id:
            field, value = "linked_submittal_id", item.linked_submittal_id
            require(item.source_ref, "procurement.csv", field, value, submittals, "submittal")
        for field, value in (
            ("install_activity_id", item.install_activity_id),
            ("inspection_activity_id", item.inspection_activity_id),
        ):
            if value:
                require(item.source_ref, "procurement.csv", field, value, activities, "activity")
    return errors
