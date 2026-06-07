"""Pydantic schemas for skill gap and gap analysis endpoints."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SkillGapResponse(BaseModel):
    """Response schema for a single skill gap row."""

    model_config = {"from_attributes": True}

    id: uuid.UUID
    job_description_id: uuid.UUID
    user_id: uuid.UUID
    skill_name: str
    match_type: Literal["strong", "partial", "gap"]
    confidence_score: float | None
    bridge_suggestion: str | None
    evidence: str | None
    created_at: datetime


class GapAnalysisResult(BaseModel):
    """
    The full 'prep profile' returned by POST /jd/{jd_id}/analyze.

    Aggregates skill_gaps rows into summary counts and a readiness percentage.
    """

    jd_id: uuid.UUID
    user_id: uuid.UUID
    total_skills_analyzed: int
    strong_count: int
    partial_count: int
    gap_count: int
    readiness_pct: float = Field(description="(strong + partial) / total * 100")
    gaps: list[SkillGapResponse]
