import uuid
from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.domain.enums import SubmittalStatus
from app.models.base import ProjectScopedMixin


class Submittal(Base, ProjectScopedMixin):
    __tablename__ = "submittals"
    __table_args__ = (UniqueConstraint("project_id", "external_id"),)

    external_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(500))
    party_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("parties.id", ondelete="SET NULL")
    )
    submitted_date: Mapped[date | None] = mapped_column(Date)
    required_approval_date: Mapped[date | None] = mapped_column(Date)
    approved_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(32), default=SubmittalStatus.NOT_SUBMITTED)
    source_ref: Mapped[str] = mapped_column(String(255), default="")


class SubmittalActivity(Base, ProjectScopedMixin):
    __tablename__ = "submittal_activities"
    __table_args__ = (UniqueConstraint("submittal_id", "activity_id"),)

    submittal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("submittals.id", ondelete="CASCADE"))
    activity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("activities.id", ondelete="CASCADE"))


class ProcurementItem(Base, ProjectScopedMixin):
    __tablename__ = "procurement_items"
    __table_args__ = (
        UniqueConstraint("project_id", "external_id"),
        CheckConstraint("lead_time_days >= 0", name="non_negative_lead_time"),
    )

    external_id: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(500))
    party_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("parties.id", ondelete="SET NULL")
    )
    linked_submittal_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("submittals.id", ondelete="SET NULL")
    )
    # ASSUMPTION: calendar days, from order placement to delivery on site.
    lead_time_days: Mapped[int] = mapped_column(Integer)
    order_date: Mapped[date | None] = mapped_column(Date)
    expected_delivery: Mapped[date | None] = mapped_column(Date)
    required_on_site_date: Mapped[date | None] = mapped_column(Date)
    install_activity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("activities.id", ondelete="SET NULL")
    )
    # Follows installation, so it feeds impact analysis and is not itself a prerequisite.
    inspection_activity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("activities.id", ondelete="SET NULL")
    )
    source_ref: Mapped[str] = mapped_column(String(255), default="")
