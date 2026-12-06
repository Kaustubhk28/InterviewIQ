"""
SQLAlchemy ORM models for the story bank tables (Stage 2, Evening 1).

Mirrors the schema in infra/postgres/002_story_bank.sql exactly.
Uses the PostgreSQL enum type story_rating ('Shaky', 'Solid', 'Nailed it').

Design notes:
- Story.facts_used holds keys into the canonical facts file in the repo,
  not a facts table — one file stays the source of truth.
- StoryAttempt rows are append-only history; session/answer links are
  plain FK columns (SET NULL) with no ORM relationship so deleting a
  session never destroys practice history and Session/Answer stay untouched.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, ForeignKey, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User

TZ = TIMESTAMP(timezone=True)

STORY_RATINGS = ("Shaky", "Solid", "Nailed it")


class Story(Base):
    __tablename__ = "stories"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    competencies: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    full_version: Mapped[str] = mapped_column(Text, nullable=False)
    facts_used: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    current_rating: Mapped[str] = mapped_column(
        SAEnum(*STORY_RATINGS, name="story_rating", create_type=False),
        nullable=False,
        default="Shaky",
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="pilot")
    updated_at: Mapped[datetime] = mapped_column(
        TZ,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="stories")
    attempts: Mapped[list["StoryAttempt"]] = relationship(back_populates="story", cascade="all, delete-orphan")


class StoryAttempt(Base):
    __tablename__ = "story_attempts"

    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"), nullable=False)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    answer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("answers.id", ondelete="SET NULL"), nullable=True)
    rating_after: Mapped[str] = mapped_column(
        SAEnum(*STORY_RATINGS, name="story_rating", create_type=False),
        nullable=False,
    )
    score_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    consistency_flagged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Relationships
    story: Mapped["Story"] = relationship(back_populates="attempts")
