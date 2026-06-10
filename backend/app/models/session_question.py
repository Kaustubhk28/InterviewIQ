"""
SQLAlchemy ORM model for the session_questions table.

Maps questions to sessions with position ordering and follow-up chains.
UNIQUE(session_id, position) ensures no duplicate positions per session.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, SmallInteger, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.answer import Answer
    from app.models.question import Question
    from app.models.session import Session

TZ = TIMESTAMP(timezone=True)


class SessionQuestion(Base):
    __tablename__ = "session_questions"
    __table_args__ = (UniqueConstraint("session_id", "position"),)

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("questions.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_followup: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    parent_question_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("session_questions.id"), nullable=True
    )
    asked_at: Mapped[datetime | None] = mapped_column(TZ, nullable=True)

    # Relationships
    session: Mapped["Session"] = relationship(back_populates="session_questions")
    question: Mapped["Question"] = relationship(back_populates="session_questions")
    answers: Mapped[list["Answer"]] = relationship(
        back_populates="session_question", cascade="all, delete-orphan"
    )
    children: Mapped[list["SessionQuestion"]] = relationship(
        "SessionQuestion",
        foreign_keys=[parent_question_id],
        back_populates="parent",
    )
    parent: Mapped["SessionQuestion | None"] = relationship(
        "SessionQuestion",
        foreign_keys=[parent_question_id],
        back_populates="children",
        remote_side="SessionQuestion.id",
    )
