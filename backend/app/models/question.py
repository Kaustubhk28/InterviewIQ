"""
SQLAlchemy ORM model for the questions table.

Stores both static curated questions and Claude-generated questions.
No updated_at — Base provides id + created_at only.
"""

from typing import Any

from sqlalchemy import Boolean, SmallInteger, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Question(Base):
    __tablename__ = "questions"

    category: Mapped[str] = mapped_column(
        SAEnum(
            "behavioral_universal",
            "behavioral_company_lp",
            "technical_sql",
            "technical_python_dsa",
            "technical_ml",
            "technical_statistics",
            "technical_system_design",
            "technical_data_modeling",
            "case_study",
            "resume_deep_dive",
            name="question_category",
            create_type=False,
        ),
        nullable=False,
    )
    subcategory: Mapped[str | None] = mapped_column(String(100), nullable=True)
    difficulty: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=3)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(
        SAEnum("static", "generated", name="question_source", create_type=False),
        nullable=False,
        default="static",
    )
    company_tag: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lp_tag: Mapped[str | None] = mapped_column(String(100), nullable=True)
    expected_format: Mapped[str | None] = mapped_column(Text, nullable=True)
    sample_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Relationships
    session_questions: Mapped[list["SessionQuestion"]] = relationship(  # noqa: F821
        back_populates="question"
    )
