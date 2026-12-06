"""
Pydantic schemas for answer submission and response.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.question import QuestionInSession


class AnswerSubmit(BaseModel):
    """Body for POST /sessions/{id}/answers."""

    session_question_id: uuid.UUID
    answer_text: str = Field(min_length=10, description="Your answer (minimum 10 characters)")
    answer_mode: Literal["text", "voice", "video"] = Field(
        default="text", description="Typing, voice, or camera rung mode. Gated by the user's ladder rung."
    )


class AnswerResponse(BaseModel):
    """
    Response after submitting an answer.
    Includes full scoring, feedback, and the next question (or completion signal).
    """

    model_config = {"from_attributes": True}

    answer_id: uuid.UUID
    session_question_id: uuid.UUID
    position: int

    # Behavioral scores
    score_ambiguity: int | None
    score_scope_influence: int | None
    score_execution: int | None
    score_communication: int | None
    score_impact: int | None
    total_score: float | None

    # STAR detection
    star_detected: bool
    star_quality: dict | None

    # Delivery metrics (voice answers; None for typed)
    wpm: float | None
    filler_count: int | None
    filler_counts: dict | None

    # Feedback
    feedback_text: str | None
    improvement_suggestion: str | None
    rewrite_example: str | None

    # Navigation
    next_question: QuestionInSession | None
    session_complete: bool
