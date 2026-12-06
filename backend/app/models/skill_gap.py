"""
SQLAlchemy ORM model for the skill_gaps table.

Mirrors the schema in infra/postgres/001_initial_schema.sql exactly.
Uses the existing PostgreSQL enum type skill_match_type ('strong', 'partial', 'gap').
UNIQUE(job_description_id, skill_name) is enforced at the DB level.
"""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Enum as SAEnum
from sqlalchemy import Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.job_description import JobDescription
    from app.models.user import User


class SkillGap(Base):
    __tablename__ = "skill_gaps"

    job_description_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_descriptions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    skill_name: Mapped[str] = mapped_column(String(255), nullable=False)
    match_type: Mapped[str] = mapped_column(
        SAEnum("strong", "partial", "gap", name="skill_match_type", create_type=False),
        nullable=False,
    )
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    bridge_suggestion: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    job_description: Mapped["JobDescription"] = relationship(back_populates="skill_gaps")
    user: Mapped["User"] = relationship(back_populates="skill_gaps")
