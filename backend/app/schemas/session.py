"""
Pydantic schemas for session lifecycle API.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.schemas.question import QuestionInSession, QuestionWithAnswer


class SessionCreate(BaseModel):
    """Body for POST /sessions."""

    user_id: uuid.UUID
    jd_id: uuid.UUID | None = None
    persona: Literal["alex", "jordan", "morgan"] = "alex"
    confidence_level: Literal["1", "2", "3", "4", "5"] = "1"


class SessionResponse(BaseModel):
    """Returned after creating or fetching a session."""

    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID
    job_description_id: uuid.UUID | None
    interview_type: str
    persona: str
    confidence_level: str
    status: str
    total_questions: int
    overall_score: float | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class SessionStartResponse(BaseModel):
    """Returned after POST /sessions/{id}/start."""

    session_id: uuid.UUID
    status: str
    first_question: QuestionInSession


class SessionSummaryResponse(BaseModel):
    """Full session results returned by GET /sessions/{id}/summary."""

    session_id: uuid.UUID
    user_id: uuid.UUID
    interview_type: str
    persona: str
    overall_score: float | None
    duration_seconds: int | None
    executive_summary: dict[str, Any] | None
    questions: list[QuestionWithAnswer]
