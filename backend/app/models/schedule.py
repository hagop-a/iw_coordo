import uuid
from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.domain.enums import ActivityStatus, ActivityType
from app.models.base import ProjectScopedMixin


class Activity(Base, ProjectScopedMixin):
    __tablename__ = "activities"
    __table_args__ = (UniqueConstraint("project_id", "external_id"),)

    external_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(500))
    party_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("parties.id", ondelete="SET NULL")
    )
    planned_start: Mapped[date | None] = mapped_column(Date)
    planned_finish: Mapped[date | None] = mapped_column(Date)
    actual_start: Mapped[date | None] = mapped_column(Date)
    actual_finish: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), default=ActivityStatus.NOT_STARTED)
    activity_type: Mapped[str] = mapped_column(String(32), default=ActivityType.TASK)
    is_milestone: Mapped[bool] = mapped_column(Boolean, default=False)
    source_ref: Mapped[str] = mapped_column(String(255), default="")


class ActivityDependency(Base, ProjectScopedMixin):
    __tablename__ = "activity_dependencies"
    __table_args__ = (
        UniqueConstraint("predecessor_id", "successor_id", "type"),
        CheckConstraint("type IN ('FS', 'SS', 'FF', 'SF')", name="valid_relationship_type"),
    )

    predecessor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE")
    )
    successor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activities.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(2))
    # ASSUMPTION: whole calendar days. Negative values are leads.
    lag_days: Mapped[int] = mapped_column(Integer, default=0)
    source_ref: Mapped[str] = mapped_column(String(255), default="")


class ActivityGate(Base, ProjectScopedMixin):
    """A hold point: the gated activity may not start until the gate activity finishes.

    ASSUMPTION: gates are explicit prerequisites, such as above-ceiling inspection before ceiling
    close-up. Inspecting work after installing it is normal, so an install is not automatically
    in conflict with an inspection that follows it.
    """

    __tablename__ = "activity_gates"
    __table_args__ = (UniqueConstraint("gated_activity_id", "gate_activity_id"),)

    gated_activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE")
    )
    gate_activity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activities.id", ondelete="CASCADE")
    )
    source_ref: Mapped[str] = mapped_column(String(255), default="")
