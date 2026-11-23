"""Vocabulary shared by models, parsers, checkers, and the API.

Stored as plain strings rather than Postgres enums so that new values, such as a spatial
conflict type, do not require a type migration.
"""

from enum import StrEnum


class Discipline(StrEnum):
    ARCHITECT = "architect"
    STRUCTURAL = "structural"
    MEP = "mep"
    HVAC = "hvac"
    ELECTRICAL = "electrical"
    PLUMBING = "plumbing"
    FIRE_PROTECTION = "fire_protection"
    GC = "gc"
    OWNER = "owner"
    PROCUREMENT = "procurement"
    OTHER = "other"


class ActivityStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETE = "complete"


class ActivityType(StrEnum):
    TASK = "task"
    INSTALL = "install"
    INSPECTION = "inspection"
    APPROVAL = "approval"
    MILESTONE = "milestone"


class RelationshipType(StrEnum):
    FS = "FS"
    SS = "SS"
    FF = "FF"
    SF = "SF"


class SubmittalStatus(StrEnum):
    NOT_SUBMITTED = "not_submitted"
    SUBMITTED = "submitted"
    IN_REVIEW = "in_review"
    REJECTED = "rejected"
    APPROVED = "approved"


class ConflictType(StrEnum):
    SEQUENCE = "sequence"
    PROCUREMENT = "procurement"
    SHOP_DRAWING = "shop_drawing"


class DrawingRole(StrEnum):
    """Who a drawing speaks for: the design team's intent, or a fabricator's submittal."""

    DESIGN = "design"
    SHOP = "shop"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ConflictStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class AIStatus(StrEnum):
    PENDING = "pending"
    COMPLETE = "complete"
    FAILED = "failed"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class FileKind(StrEnum):
    SCHEDULE_XER = "schedule_xer"
    ACTIVITIES_CSV = "activities_csv"
    DEPENDENCIES_CSV = "dependencies_csv"
    GATES_CSV = "gates_csv"
    SUBMITTALS_CSV = "submittals_csv"
    PROCUREMENT_CSV = "procurement_csv"
    DOCUMENT = "document"


class UploadStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    IMPORTED = "imported"
