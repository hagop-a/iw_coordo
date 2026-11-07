from datetime import date

from sqlalchemy import Date, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import IdMixin, ProjectScopedMixin, TenantMixin, TimestampMixin


class Organization(Base, IdMixin, TimestampMixin):
    """The tenant itself, so its own id takes the place of org_id."""

    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(255))


class Project(Base, TenantMixin):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(255))
    # Every "today" comparison uses this date, never the system clock, so results are repeatable.
    # ASSUMPTION: corresponds to P6 PROJECT.last_recalc_date when imported from XER.
    data_date: Mapped[date | None] = mapped_column(Date)


class Party(Base, ProjectScopedMixin):
    __tablename__ = "parties"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    name: Mapped[str] = mapped_column(String(255))
    discipline: Mapped[str] = mapped_column(String(32))
