"""
API tests for the five-minute daily mode and the in-app nudge (Stage 4, Evening 3).

Claude question generation is mocked at the service layer. Cleanup removes
the user (cascading sessions, stories, attempts) plus orphaned questions.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.database import async_session_factory
from app.models.question import Question
from app.models.session_question import SessionQuestion
from app.models.story import Story
from app.models.user import User
from app.services.story_service import build_nudge

_MOCK_QUESTION = [
    {
        "question_text": "Tell me about a time you turned a vague request into a shipped result.",
        "category": "behavioral_universal",
        "subcategory": "ambiguity",
        "difficulty": 3,
        "expected_format": "STAR",
        "sample_answer": "Situation, task, action, quantified result.",
    }
]


async def _make_user_with_stories(n=2):
    async with async_session_factory() as db:
        user = User(
            email=f"daily_{uuid.uuid4().hex[:8]}@example.com",
            display_name="Daily",
            password_hash="",
        )
        db.add(user)
        await db.flush()
        for i in range(n):
            db.add(
                Story(
                    user_id=user.id,
                    title=f"Daily story {i}",
                    competencies=["Impact"],
                    full_version="A long enough full version of the story for tests.",
                    facts_used=[],
                    current_rating="Shaky" if i == 0 else "Solid",
                    source="test",
                )
            )
        await db.commit()
        return str(user.id)


async def _cleanup_user(user_id):
    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_id))
        if user is not None:
            await db.delete(user)
            await db.flush()
        orphaned = await db.execute(
            Question.__table__.delete().where(
                ~Question.id.in_(SessionQuestion.__table__.select().with_only_columns(SessionQuestion.question_id))
            )
        )
        del orphaned
        await db.commit()


@pytest.mark.asyncio
async def test_daily_practice_returns_story_and_single_question(client):
    """Daily mode: tonight's top story plus one generated question, 1-question session."""
    user_id = await _make_user_with_stories()
    try:
        with patch(
            "app.services.interview_service.generate_behavioral_questions",
            new=AsyncMock(return_value=_MOCK_QUESTION),
        ) as mock_gen:
            response = await client.post(f"/api/v1/users/{user_id}/daily-practice")
        assert response.status_code == 201
        body = response.json()
        assert body["story"]["title"] == "Daily story 0"
        assert body["story"]["reason"].strip()
        assert "vague request into a shipped result" in body["question"]["question_text"]
        assert body["question"]["position"] == 1

        _, kwargs = mock_gen.call_args
        assert kwargs["n"] == 1
        assert kwargs["story_context"]["title"] == "Daily story 0"

        async with async_session_factory() as db:
            from app.models.session import Session

            session = await db.get(Session, uuid.UUID(body["session_id"]))
            assert session.total_questions == 1
            assert session.status == "active"
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_daily_practice_empty_bank_returns_422(client):
    response = await client.post(
        "/api/v1/users",
        json={"email": f"emptyd_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Empty"},
    )
    user_id = response.json()["id"]
    try:
        response = await client.post(f"/api/v1/users/{user_id}/daily-practice")
        assert response.status_code == 422
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_daily_practice_unknown_jd_returns_404(client):
    user_id = await _make_user_with_stories()
    try:
        response = await client.post(f"/api/v1/users/{user_id}/daily-practice?jd_id={uuid.uuid4()}")
        assert response.status_code == 404
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_nudge_names_tonights_top_pick(client):
    """Nudge story matches tonight's set top pick; offered flag is a bool."""
    user_id = await _make_user_with_stories()
    try:
        nudge = (await client.get(f"/api/v1/users/{user_id}/nudge")).json()
        top = (await client.get(f"/api/v1/users/{user_id}/tonights-set?size=1")).json()["picks"][0]
        assert nudge["story_title"] == top["title"] == "Daily story 0"
        assert nudge["reason"] == top["reason"]
        assert isinstance(nudge["offered"], bool)
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_build_nudge_evening_window():
    """Offered from 6 PM, silent in the morning — service level, explicit hours."""
    user_id = await _make_user_with_stories()
    try:
        async with async_session_factory() as db:
            evening = await build_nudge(db, uuid.UUID(user_id), current_hour=19)
            morning = await build_nudge(db, uuid.UUID(user_id), current_hour=9)
        assert evening["offered"] is True
        assert evening["story_title"] == "Daily story 0"
        assert morning["offered"] is False
        assert morning["story_title"] == "Daily story 0"
    finally:
        await _cleanup_user(user_id)
