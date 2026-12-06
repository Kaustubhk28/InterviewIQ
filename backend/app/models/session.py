"""
SQLAlchemy ORM model for the sessions table.

Each session belongs to one user, optionally links to a JD,
and tracks the full interview lifecycle from setup → active → completed.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum as SAEnum
from sqlalchemy import Float, ForeignKey, Integer, SmallInteger, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.job_description import JobDescription
    from app.models.session_question import SessionQuestion
    from app.models.user import User

TZ = TIMESTAMP(timezone=True)


class Session(Base):
    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    job_description_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_descriptions.id", ondelete="SET NULL"), nullable=True
    )
    interview_type: Mapped[str] = mapped_column(
        SAEnum(
            "behavioral",
            "resume_deep_dive",
            "sql",
            "python_dsa",
            "ml_concepts",
            "statistics",
            "system_design",
            "case_study",
            "data_modeling",
            name="interview_type",
            create_type=False,
        ),
        nullable=False,
    )
    confidence_level: Mapped[str] = mapped_column(
        SAEnum("1", "2", "3", "4", "5", name="confidence_level", create_type=False),
        nullable=False,
        default="1",
    )
    persona: Mapped[str] = mapped_column(
        SAEnum("alex", "jordan", "morgan", name="persona_type", create_type=False),
        nullable=False,
        default="alex",
    )
    status: Mapped[str] = mapped_column(
        SAEnum(
            "setup",
            "warmup",
            "active",
            "paused",
            "completed",
            "abandoned",
            name="session_status",
            create_type=False,
        ),
        nullable=False,
        default="setup",
    )
    started_at: Mapped[datetime | None] = mapped_column(TZ, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(TZ, nullable=True)
    total_questions: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    executive_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(TZ, nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    user: Mapped["User"] = relationship(back_populates="sessions")
    job_description: Mapped["JobDescription | None"] = relationship(back_populates="sessions")
    session_questions: Mapped[list["SessionQuestion"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="SessionQuestion.position"
    )
