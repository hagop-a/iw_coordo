"""Plain records exchanged by parsers, checkers, and impact analysis. No database access.

Records refer to one another by external id, the identifier a project team recognizes, so
conflict evidence and fingerprints stay stable when a project is re-imported.
"""

from dataclasses import dataclass, field
from datetime import date

from app.domain.enums import (
    ActivityStatus,
    ActivityType,
    Discipline,
    DrawingRole,
    RelationshipType,
    SubmittalStatus,
)
from app.domain.units import format_feet

UNASSIGNED_PARTY = "Unassigned"


@dataclass(frozen=True)
class ActivityRecord:
    external_id: str
    name: str
    party: str = UNASSIGNED_PARTY
    discipline: Discipline = Discipline.OTHER
    planned_start: date | None = None
    planned_finish: date | None = None
    actual_start: date | None = None
    actual_finish: date | None = None
    status: ActivityStatus = ActivityStatus.NOT_STARTED
    activity_type: ActivityType = ActivityType.TASK
    is_milestone: bool = False
    source_ref: str = ""

    @property
    def effective_start(self) -> date | None:
        """ASSUMPTION: what actually happened overrides what was planned."""
        return self.actual_start or self.planned_start

    @property
    def effective_finish(self) -> date | None:
        return self.actual_finish or self.planned_finish

    @property
    def is_complete(self) -> bool:
        return self.status == ActivityStatus.COMPLETE


@dataclass(frozen=True)
class DependencyRecord:
    predecessor_id: str
    successor_id: str
    type: RelationshipType = RelationshipType.FS
    lag_days: int = 0
    source_ref: str = ""


@dataclass(frozen=True)
class GateRecord:
    gated_activity_id: str
    gate_activity_id: str
    source_ref: str = ""


@dataclass(frozen=True)
class SubmittalRecord:
    external_id: str
    name: str
    party: str = UNASSIGNED_PARTY
    discipline: Discipline = Discipline.OTHER
    submitted_date: date | None = None
    required_approval_date: date | None = None
    approved_date: date | None = None
    status: SubmittalStatus = SubmittalStatus.NOT_SUBMITTED
    linked_activity_ids: tuple[str, ...] = ()
    source_ref: str = ""


@dataclass(frozen=True)
class ProcurementRecord:
    external_id: str
    name: str
    lead_time_days: int
    party: str = UNASSIGNED_PARTY
    discipline: Discipline = Discipline.OTHER
    linked_submittal_id: str | None = None
    order_date: date | None = None
    expected_delivery: date | None = None
    required_on_site_date: date | None = None
    install_activity_id: str | None = None
    inspection_activity_id: str | None = None
    source_ref: str = ""


# Page coordinates in points: x from the left edge, top from the top edge, as pdfplumber reports.
BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class GridCoordinate:
    """A position along one plan axis: a named grid line plus an offset in feet past it."""

    grid: str
    offset_ft: float = 0.0

    def __str__(self) -> str:
        if self.offset_ft == 0:
            return self.grid
        sign = "+" if self.offset_ft > 0 else "-"
        return f"{self.grid}{sign}{format_feet(abs(self.offset_ft))}"


@dataclass(frozen=True)
class DrawingSheetRecord:
    """One plan sheet read from a PDF, kept so that a sheet with no readable members is visible."""

    document: str
    page: int
    sheet: str
    role: DrawingRole
    level: str | None
    submittal_id: str | None = None
    member_count: int = 0
    revision: int | None = None  # The submittal revision in the title block, if it gives one.


@dataclass(frozen=True)
class DrawingMemberRecord:
    """A steel member drawn on a plan, with what its labels and bill of materials say about it.

    `line` is the grid position the member runs along; `start` and `end` are where it begins and
    ends along that line. A member on grid line 2 from B to C has line 2, start B and end C.
    """

    external_id: str
    role: DrawingRole
    document: str
    page: int
    sheet: str
    level: str
    runs_along: str  # "x" for a member drawn left to right, "y" for one drawn bottom to top
    line: GridCoordinate
    start: GridCoordinate
    end: GridCoordinate
    size: str | None = None
    # Inches. 0.0 means the drawing says there is none; None means the drawing does not say.
    camber_in: float | None = None
    tos_in: float | None = None
    mark: str | None = None
    submittal_id: str | None = None
    bbox: BBox | None = None
    source_ref: str = ""

    @property
    def location(self) -> str:
        return f"{self.line}/{self.start}-{self.end}"


@dataclass
class ProjectSnapshot:
    """Everything a checker may read: one project's data, as of one data date."""

    data_date: date | None = None
    activities: list[ActivityRecord] = field(default_factory=list)
    dependencies: list[DependencyRecord] = field(default_factory=list)
    gates: list[GateRecord] = field(default_factory=list)
    submittals: list[SubmittalRecord] = field(default_factory=list)
    procurement: list[ProcurementRecord] = field(default_factory=list)
    drawing_sheets: list[DrawingSheetRecord] = field(default_factory=list)
    drawing_members: list[DrawingMemberRecord] = field(default_factory=list)
