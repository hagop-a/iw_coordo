"""Combines uploaded files into one validated ProjectSnapshot."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.domain.enums import DrawingRole, FileKind
from app.domain.records import ProjectSnapshot
from app.parsers.csv_importers import (
    parse_activities_csv,
    parse_dependencies_csv,
    parse_gates_csv,
    parse_procurement_csv,
    parse_submittals_csv,
)
from app.parsers.drawings import DrawingFile, parse_drawing_pdf
from app.parsers.errors import RowError
from app.parsers.references import validate_references
from app.parsers.xer import parse_xer


@dataclass
class BundleResult:
    snapshot: ProjectSnapshot = field(default_factory=ProjectSnapshot)
    errors: list[RowError] = field(default_factory=list)
    warnings: list[RowError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def build_snapshot(
    files: dict[FileKind, tuple[str, bytes]], drawings: Sequence[DrawingFile] = ()
) -> BundleResult:
    """Parse each (filename, content) pair and validate references between files.

    An XER file takes priority over activity and dependency CSVs when both are provided.
    Drawings are PDFs, each marked as the design team's or a fabricator's.
    """
    bundle = BundleResult()
    snapshot = bundle.snapshot

    def absorb(result) -> list:
        bundle.errors.extend(result.errors)
        bundle.warnings.extend(result.warnings)
        return result.records

    if FileKind.SCHEDULE_XER in files:
        name, content = files[FileKind.SCHEDULE_XER]
        xer = parse_xer(content, name)
        bundle.errors.extend(xer.errors)
        bundle.warnings.extend(xer.warnings)
        snapshot.data_date = xer.data_date
        snapshot.activities = xer.activities
        snapshot.dependencies = xer.dependencies
    else:
        if FileKind.ACTIVITIES_CSV in files:
            name, content = files[FileKind.ACTIVITIES_CSV]
            snapshot.activities = absorb(parse_activities_csv(content, name))
        if FileKind.DEPENDENCIES_CSV in files:
            name, content = files[FileKind.DEPENDENCIES_CSV]
            snapshot.dependencies = absorb(parse_dependencies_csv(content, name))

    if FileKind.GATES_CSV in files:
        name, content = files[FileKind.GATES_CSV]
        snapshot.gates = absorb(parse_gates_csv(content, name))
    if FileKind.SUBMITTALS_CSV in files:
        name, content = files[FileKind.SUBMITTALS_CSV]
        snapshot.submittals = absorb(parse_submittals_csv(content, name))
    if FileKind.PROCUREMENT_CSV in files:
        name, content = files[FileKind.PROCUREMENT_CSV]
        snapshot.procurement = absorb(parse_procurement_csv(content, name))

    for drawing in drawings:
        parsed = parse_drawing_pdf(drawing)
        bundle.errors.extend(parsed.errors)
        bundle.warnings.extend(parsed.warnings)
        snapshot.drawing_sheets.extend(parsed.sheets)
        snapshot.drawing_members.extend(parsed.records)

    bundle.errors.extend(validate_references(snapshot))
    bundle.warnings.extend(_unknown_drawing_submittals(snapshot))
    return bundle


def _unknown_drawing_submittals(snapshot: ProjectSnapshot) -> list[RowError]:
    """A shop drawing naming a submittal the log does not have cannot be tied to the schedule."""
    if not snapshot.submittals:
        return []
    known = {submittal.external_id for submittal in snapshot.submittals}
    return [
        RowError(
            sheet.document,
            0,
            None,
            f"sheet {sheet.sheet} names submittal {sheet.submittal_id}, which is not in the log",
            page=sheet.page,
        )
        for sheet in snapshot.drawing_sheets
        if sheet.role == DrawingRole.SHOP and sheet.submittal_id and sheet.submittal_id not in known
    ]
