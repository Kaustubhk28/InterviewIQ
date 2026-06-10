"""
Pydantic schemas for question-related API responses.
"""

import uuid
from typing import Literal

from pydantic import BaseModel


class QuestionInSession(BaseModel):
    """A question as it appears during an active session."""

    model_config = {"from_attributes": True}

    session_question_id: uuid.UUID
    position: int
    question_text: str
    expected_format: str | None


class QuestionWithAnswer(BaseModel):
    """A session question hydrated with its answer (for summary view)."""

    model_config = {"from_attributes": True}

    session_question_id: uuid.UUID
    position: int
    question_text: str
    expected_format: str | None
    answer: "AnswerInSummary | None" = None


class AnswerInSummary(BaseModel):
    """Compact answer representation used inside QuestionWithAnswer."""

    model_config = {"from_attributes": True}

    id: uuid.UUID
    answer_text: str | None
    score_ambiguity: int | None
    score_scope_influence: int | None
    score_execution: int | None
    score_communication: int | None
    score_impact: int | None
    total_score: float | None
    star_detected: bool
    star_quality: dict | None
    feedback_text: str | None
    improvement_suggestion: str | None
    rewrite_example: str | None


# Resolve forward ref
QuestionWithAnswer.model_rebuild()
