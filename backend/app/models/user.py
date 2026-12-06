"""
SQLAlchemy ORM model for the users table.

Mirrors the schema in infra/postgres/001_initial_schema.sql exactly.
No auth in Phase 1 — password_hash defaults to empty string.
"""

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.job_description import JobDescription
    from app.models.session import Session
    from app.models.skill_gap import SkillGap
    from app.models.story import Story

# Timezone-aware timestamp type for PostgreSQL
TZ = TIMESTAMP(timezone=True)


class User(Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_s3_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    skills: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    experience_years: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_mentor: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    current_rung: Mapped[str] = mapped_column(String(20), nullable=False, default="typing")
    rung_advanced_at: Mapped[datetime | None] = mapped_column(TZ, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(TZ, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        TZ,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    job_descriptions: Mapped[list["JobDescription"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    skill_gaps: Mapped[list["SkillGap"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    sessions: Mapped[list["Session"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    stories: Mapped[list["Story"]] = relationship(back_populates="user", cascade="all, delete-orphan")
