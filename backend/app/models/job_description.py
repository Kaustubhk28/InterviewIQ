"""
SQLAlchemy ORM model for the job_descriptions table.

Mirrors the schema in infra/postgres/001_initial_schema.sql exactly.
Each JD belongs to one user and can have many skill_gaps.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.session import Session
    from app.models.skill_gap import SkillGap
    from app.models.user import User

# Timezone-aware timestamp type for PostgreSQL
TZ = TIMESTAMP(timezone=True)


class JobDescription(Base):
    __tablename__ = "job_descriptions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    company_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    seniority_level: Mapped[str | None] = mapped_column(String(50), nullable=True)
    required_skills: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    tech_stack: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    interview_focus_weights: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        TZ,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="job_descriptions")
    skill_gaps: Mapped[list["SkillGap"]] = relationship(
        back_populates="job_description", cascade="all, delete-orphan"
    )
    sessions: Mapped[list["Session"]] = relationship(
        back_populates="job_description"
    )
