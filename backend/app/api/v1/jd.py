"""
Job description endpoints.

POST /api/v1/jd           — submit raw JD text; Claude parses and stores it
GET  /api/v1/jd/{jd_id}  — retrieve a parsed JD by ID
"""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.job_description import JobDescription
from app.models.user import User
from app.schemas.job_description import JDCreate, JDResponse
from app.services import claude_service
from app.services.claude_service import ClaudeAPIError, ClaudeParseError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/jd", tags=["job-descriptions"])


@router.post("", response_model=JDResponse, status_code=status.HTTP_201_CREATED)
async def create_job_description(body: JDCreate, db: AsyncSession = Depends(get_db)) -> JDResponse:
    """
    Submit a job description for AI parsing.

    Claude extracts: company name, role title, seniority level, required skills,
    tech stack, and estimated interview focus weights.
    """
    # Validate user exists
    user_result = await db.execute(select(User).where(User.id == body.user_id))
    if not user_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="User not found")

    # Parse with Claude
    try:
        parsed = await claude_service.parse_job_description(body.raw_text)
    except (ClaudeAPIError, ClaudeParseError) as exc:
        logger.error("JD Claude parsing failed: %s", exc)
        raise HTTPException(status_code=502, detail="AI parsing failed. Please try again.") from exc

    jd = JobDescription(
        user_id=body.user_id,
        raw_text=body.raw_text,
        source_url=body.source_url,
        company_name=parsed.get("company_name"),
        role_title=parsed.get("role_title"),
        seniority_level=parsed.get("seniority_level"),
        required_skills=parsed.get("required_skills", []),
        tech_stack=parsed.get("tech_stack", []),
        interview_focus_weights=parsed.get("interview_focus_weights", {}),
    )
    db.add(jd)
    await db.flush()
    return JDResponse.model_validate(jd)


@router.get("/{jd_id}", response_model=JDResponse)
async def get_job_description(jd_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> JDResponse:
    """Retrieve a job description by ID."""
    result = await db.execute(select(JobDescription).where(JobDescription.id == jd_id))
    jd = result.scalar_one_or_none()
    if not jd:
        raise HTTPException(status_code=404, detail="Job description not found")
    return JDResponse.model_validate(jd)
