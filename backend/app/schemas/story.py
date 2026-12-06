"""
Pydantic schemas for story practice API (Stage 4, Evening 1).
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.question import QuestionInSession

Rating = Literal["Shaky", "Solid", "Nailed it"]


class AttemptCreate(BaseModel):
    """Body for POST /stories/{story_id}/attempts."""

    attempt_text: str
    rating_after: Rating
    score: float | None = None
    feedback: str | None = None
    session_id: uuid.UUID | None = None
    answer_id: uuid.UUID | None = None
    duration_seconds: float | None = Field(default=None, description="Speaking time; wpm stays null without it")


class AttemptResponse(BaseModel):
    """A recorded practice attempt with its consistency verdict."""

    id: uuid.UUID
    story_id: uuid.UUID
    rating_after: str
    consistency_flagged: bool
    mismatched_facts: list[str]
    score: float | None
    feedback: str | None
    wpm: float | None
    filler_count: int | None
    created_at: datetime


class WeakStoryItem(BaseModel):
    """One of the user's weakest stories."""

    story_id: uuid.UUID
    title: str
    competencies: list[str]
    effective_rating: str
    attempts: int
    flags: int


class WeakCompetencyItem(BaseModel):
    """One competency ranked by average story rank."""

    competency: str
    stories: int
    avg_rank: float
    flags: int


class WeakSpotsResponse(BaseModel):
    """Weakest stories and competencies over the user's full history."""

    stories: list[WeakStoryItem]
    competencies: list[WeakCompetencyItem]


class TonightPick(BaseModel):
    """One story in tonight's set, with its one-line reason."""

    story_id: uuid.UUID
    title: str
    competencies: list[str]
    effective_rating: str
    reason: str


class TonightSetResponse(BaseModel):
    """Tonight's adaptive practice set."""

    picks: list[TonightPick]
    role_title: str | None


class DailyPracticeResponse(BaseModel):
    """A five-minute daily session: one story, one question."""

    session_id: uuid.UUID
    story: TonightPick
    question: QuestionInSession


class NudgeResponse(BaseModel):
    """In-app evening nudge naming tonight's story."""

    offered: bool
    story_title: str | None
    reason: str | None
    role_title: str | None


class DeliveryTrendPoint(BaseModel):
    """One attempt's delivery metrics in story order."""

    attempted_at: datetime
    rating_after: str
    consistency_flagged: bool
    wpm: float | None
    filler_count: int | None


class DeliveryTrendResponse(BaseModel):
    """Pace and filler trends for one story, oldest first."""

    story_id: uuid.UUID
    title: str
    attempts: list[DeliveryTrendPoint]
    avg_wpm: float | None
    avg_filler_count: float | None
