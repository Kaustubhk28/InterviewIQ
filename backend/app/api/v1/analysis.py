"""
Gap analysis endpoints.

POST /api/v1/jd/{jd_id}/analyze?user_id=...
    Run a full gap analysis: Claude compares user's extracted skills against JD
    requirements, stores results in skill_gaps, returns the prep profile.
    Re-running deletes and replaces previous results for the same JD.

GET  /api/v1/jd/{jd_id}/gaps?user_id=...
    Retrieve an existing gap analysis result (prep profile).
"""

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.job_description import JobDescription
from app.models.skill_gap import SkillGap
from app.models.user import User
from app.schemas.skill_gap import GapAnalysisResult, SkillGapResponse
from app.services import claude_service
from app.services.claude_service import ClaudeAPIError, ClaudeParseError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["analysis"])


@router.post(
    "/jd/{jd_id}/analyze",
    response_model=GapAnalysisResult,
    status_code=status.HTTP_200_OK,
)
async def analyze_gaps(
    jd_id: uuid.UUID,
    user_id: uuid.UUID = Query(..., description="ID of the user whose resume to compare against the JD"),
    db: AsyncSession = Depends(get_db),
) -> GapAnalysisResult:
    """
    Run a gap analysis comparing a user's extracted resume skills against a JD.

    Requires:
      - User must have uploaded a resume (user.skills must be non-empty).
      - JD must have been successfully parsed (jd.required_skills must be non-empty).

    Side effects:
      - Deletes any existing skill_gaps rows for this (jd_id, user_id) pair.
      - Inserts fresh skill_gaps rows from the Claude response.

    Returns the full prep profile with readiness percentage.
    """
    # Load JD
    jd_result = await db.execute(select(JobDescription).where(JobDescription.id == jd_id))
    jd = jd_result.scalar_one_or_none()
    if not jd:
        raise HTTPException(status_code=404, detail="Job description not found")

    # Load user
    user_result = await db.execute(select(User).where(User.id == user_id))
    user = user_result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Guards
    if not user.skills:
        raise HTTPException(
            status_code=422,
            detail="User has no extracted skills. Upload a resume first via POST /users/{user_id}/resume.",
        )
    if not jd.required_skills:
        raise HTTPException(
            status_code=422,
            detail="Job description has no required skills to analyze against.",
        )

    # Claude gap analysis
    try:
        gap_list = await claude_service.analyze_skill_gaps(
            extracted_skills=user.skills,
            required_skills=jd.required_skills,
        )
    except (ClaudeAPIError, ClaudeParseError) as exc:
        logger.error("Gap analysis failed for jd=%s user=%s: %s", jd_id, user_id, exc)
        raise HTTPException(status_code=502, detail="AI gap analysis failed. Please try again.") from exc

    # Delete previous results for this jd+user (idempotent re-run)
    existing_result = await db.execute(
        select(SkillGap).where(
            SkillGap.job_description_id == jd_id,
            SkillGap.user_id == user_id,
        )
    )
    for old_gap in existing_result.scalars().all():
        await db.delete(old_gap)

    # Insert fresh gap rows
    new_gaps: list[SkillGap] = []
    for gap in gap_list:
        match_type = gap.get("match_type", "gap")
        if match_type not in ("strong", "partial", "gap"):
            match_type = "gap"

        raw_confidence = gap.get("confidence_score")
        confidence: float | None = None
        if raw_confidence is not None:
            confidence = max(0.0, min(1.0, float(raw_confidence)))  # clamp to [0, 1]

        sg = SkillGap(
            job_description_id=jd_id,
            user_id=user_id,
            skill_name=gap["skill_name"],
            match_type=match_type,
            confidence_score=confidence,
            bridge_suggestion=gap.get("bridge_suggestion"),
            evidence=gap.get("evidence"),
        )
        db.add(sg)
        new_gaps.append(sg)

    await db.flush()
    return _build_prep_profile(jd_id, user_id, new_gaps)


@router.get("/jd/{jd_id}/gaps", response_model=GapAnalysisResult)
async def get_gaps(
    jd_id: uuid.UUID,
    user_id: uuid.UUID = Query(..., description="ID of the user whose gap analysis to retrieve"),
    db: AsyncSession = Depends(get_db),
) -> GapAnalysisResult:
    """
    Retrieve an existing gap analysis (prep profile).

    Returns 404 if POST /jd/{jd_id}/analyze has not been run for this user yet.
    """
    result = await db.execute(
        select(SkillGap).where(
            SkillGap.job_description_id == jd_id,
            SkillGap.user_id == user_id,
        )
    )
    gaps = result.scalars().all()
    if not gaps:
        raise HTTPException(
            status_code=404,
            detail="No gap analysis found. Run POST /jd/{jd_id}/analyze first.",
        )
    return _build_prep_profile(jd_id, user_id, list(gaps))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_prep_profile(
    jd_id: uuid.UUID,
    user_id: uuid.UUID,
    gaps: list[SkillGap],
) -> GapAnalysisResult:
    """Compute aggregate counts and readiness percentage from a list of SkillGap rows."""
    strong = [g for g in gaps if g.match_type == "strong"]
    partial = [g for g in gaps if g.match_type == "partial"]
    gap_only = [g for g in gaps if g.match_type == "gap"]
    total = len(gaps)
    readiness = round((len(strong) + len(partial)) / total * 100, 1) if total > 0 else 0.0

    return GapAnalysisResult(
        jd_id=jd_id,
        user_id=user_id,
        total_skills_analyzed=total,
        strong_count=len(strong),
        partial_count=len(partial),
        gap_count=len(gap_only),
        readiness_pct=readiness,
        gaps=[SkillGapResponse.model_validate(g) for g in gaps],
    )
