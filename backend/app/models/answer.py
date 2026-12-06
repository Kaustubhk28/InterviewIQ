"""
SQLAlchemy ORM model for the answers table.

Stores user responses with full behavioral scoring (5 dimensions, 1-5),
STAR structure detection, and Claude-generated feedback.
No updated_at — uses submitted_at instead.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Float, ForeignKey, Integer, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.session_question import SessionQuestion

TZ = TIMESTAMP(timezone=True)


class Answer(Base):
    __tablename__ = "answers"

    session_question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("session_questions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="text")
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Behavioral scores: 1-5 (SMALLINT)
    score_ambiguity: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_scope_influence: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_execution: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_communication: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_impact: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)

    # Technical scores: 0.0-1.0 (REAL) — populated for technical interview types
    score_correctness: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_approach: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_cleanliness: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_complexity_aware: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Aggregated + STAR
    total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    star_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    star_quality: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    # Delivery metrics (Stage 5 Evening 3) — voice answers only, NULL for typed
    wpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    filler_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    filler_counts: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    # Claude-generated feedback
    feedback_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    improvement_suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)
    rewrite_example: Mapped[str | None] = mapped_column(Text, nullable=True)

    attempt_number: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    submitted_at: Mapped[datetime] = mapped_column(TZ, nullable=False, server_default=func.now())

    # Relationships
    session_question: Mapped["SessionQuestion"] = relationship(back_populates="answers")
