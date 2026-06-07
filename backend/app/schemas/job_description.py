"""Pydantic schemas for job description API endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class JDCreate(BaseModel):
    """Request body for POST /jd."""

    user_id: uuid.UUID
    raw_text: str = Field(min_length=50, description="Raw job description text (min 50 chars)")
    source_url: str | None = None


class JDResponse(BaseModel):
    """Response body for job description endpoints."""

    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID
    raw_text: str
    source_url: str | None
    company_name: str | None
    role_title: str | None
    seniority_level: str | None
    required_skills: list[Any]
    tech_stack: list[Any]
    interview_focus_weights: dict[str, Any]
    is_active: bool
    created_at: datetime
