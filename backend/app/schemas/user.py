"""Pydantic schemas for user API endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    """Request body for POST /users."""

    email: EmailStr
    display_name: str = Field(min_length=1, max_length=100)


class UserResponse(BaseModel):
    """Response body for user endpoints."""

    model_config = {"from_attributes": True}

    id: uuid.UUID
    email: str
    display_name: str
    resume_s3_key: str | None
    skills: list[Any]
    experience_years: int | None
    is_mentor: bool
    current_rung: str
    rung_advanced_at: datetime | None
    created_at: datetime


class LadderCriterion(BaseModel):
    """One rung with its openly shown criteria."""

    rung: str
    changes: str
    advance_when: str
    unlocked: bool


class LadderStateResponse(BaseModel):
    """Ladder state plus criteria, shown openly in the interface."""

    current_rung: str
    rung_advanced_at: datetime | None
    allowed_modes: list[str]
    criteria: list[LadderCriterion]


class LadderUpdate(BaseModel):
    """Body for POST /users/{user_id}/ladder."""

    target_rung: str
    confirm: bool = False


class ResumeUploadResponse(BaseModel):
    """Response body for POST /users/{user_id}/resume."""

    user_id: uuid.UUID
    resume_s3_key: str
    skills_extracted: list[Any]
    experience_years: int | None
    message: str
