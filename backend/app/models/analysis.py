import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.domain.enums import AIStatus, ConflictStatus, JobStatus
from app.models.base import ProjectScopedMixin


class Upload(Base, ProjectScopedMixin):
    __tablename__ = "uploads"

    file_kind: Mapped[str] = mapped_column(String(32))
    filename: Mapped[str] = mapped_column(String(500))
    storage_path: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(32))
    validation_errors: Mapped[list] = mapped_column(JSONB, default=list)


class AnalysisJob(Base, ProjectScopedMixin):
    """Durable job state. RQ results expire, so the API reads status from this table."""

    __tablename__ = "analysis_jobs"

    status: Mapped[str] = mapped_column(String(32), default=JobStatus.QUEUED)
    current_step: Mapped[str | None] = mapped_column(String(64))
    step_results: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Conflict(Base, ProjectScopedMixin):
    __tablename__ = "conflicts"
    __table_args__ = (
        UniqueConstraint("project_id", "fingerprint"),
        Index("ix_conflicts_dashboard", "project_id", "is_active", "severity"),
    )

    type: Mapped[str] = mapped_column(String(32))
    rule_id: Mapped[str] = mapped_column(String(16))
    severity: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(500))
    evidence: Mapped[dict] = mapped_column(JSONB)
    affected_item_ids: Mapped[list] = mapped_column(JSONB, default=list)
    cascade: Mapped[dict] = mapped_column(JSONB, default=dict)
    slip_days: Mapped[int | None] = mapped_column(Integer)
    latest_feasible_date: Mapped[date | None] = mapped_column(Date)
    blocking_action: Mapped[str | None] = mapped_column(Text)

    # Stable identity across re-runs: a hash of the rule and source record ids.
    fingerprint: Mapped[str] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analysis_jobs.id", ondelete="SET NULL")
    )
    # The LLM is called again only when this hash changes.
    evidence_hash: Mapped[str] = mapped_column(String(64), default="")

    ai_explanation: Mapped[str | None] = mapped_column(Text)
    ai_recommendation: Mapped[str | None] = mapped_column(Text)
    cascade_narrative: Mapped[str | None] = mapped_column(Text)
    responsible_party_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("parties.id", ondelete="SET NULL")
    )
    cited_sources: Mapped[list] = mapped_column(JSONB, default=list)
    ai_status: Mapped[str] = mapped_column(String(16), default=AIStatus.PENDING)
    ai_model: Mapped[str | None] = mapped_column(String(100))

    status: Mapped[str] = mapped_column(String(16), default=ConflictStatus.OPEN)


class ConflictParty(Base, ProjectScopedMixin):
    __tablename__ = "conflict_parties"
    __table_args__ = (UniqueConstraint("conflict_id", "party_id"),)

    conflict_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conflicts.id", ondelete="CASCADE"))
    party_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parties.id", ondelete="CASCADE"))
