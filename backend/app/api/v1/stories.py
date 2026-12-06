"""
Story practice endpoints (Stage 4, Evening 1).

POST /stories/{story_id}/attempts   — record a practice attempt; the
consistency flag is computed server-side against canonical facts
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.story import AttemptCreate, AttemptResponse, DeliveryTrendResponse
from app.services.story_service import (
    StoryBankError,
    get_canonical_facts,
    get_delivery_trend,
    record_story_attempt,
)

router = APIRouter(prefix="/stories", tags=["stories"])


@router.post("/{story_id}/attempts", response_model=AttemptResponse, status_code=status.HTTP_201_CREATED)
async def create_story_attempt(
    story_id: uuid.UUID, body: AttemptCreate, db: AsyncSession = Depends(get_db)
) -> AttemptResponse:
    """Record one practice attempt against a story."""
    try:
        attempt = await record_story_attempt(
            db,
            story_id,
            body.attempt_text,
            body.rating_after,
            get_canonical_facts(),
            session_id=body.session_id,
            answer_id=body.answer_id,
            score=body.score,
            feedback=body.feedback,
            duration_seconds=body.duration_seconds,
        )
    except StoryBankError as exc:
        message = str(exc)
        raise HTTPException(
            status_code=404 if message.startswith("No story found") else 422,
            detail=message,
        ) from exc
    snapshot = attempt.score_snapshot or {}
    return AttemptResponse(
        id=attempt.id,
        story_id=attempt.story_id,
        rating_after=attempt.rating_after,
        consistency_flagged=attempt.consistency_flagged,
        mismatched_facts=list(snapshot.get("mismatched_facts", [])),
        score=snapshot.get("score"),
        feedback=snapshot.get("feedback"),
        wpm=snapshot.get("wpm"),
        filler_count=snapshot.get("filler_count"),
        created_at=attempt.created_at,
    )


@router.get("/{story_id}/delivery-trend", response_model=DeliveryTrendResponse)
async def get_story_delivery_trend(story_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> DeliveryTrendResponse:
    """Pace and filler trends for one story across all attempts."""
    try:
        return DeliveryTrendResponse.model_validate(await get_delivery_trend(db, story_id))
    except StoryBankError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
