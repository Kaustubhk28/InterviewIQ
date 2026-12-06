"""
API tests for story practice endpoints (Stage 4, Evening 1).

Covers POST /stories/{id}/attempts (recording + flag) and
GET /users/{id}/weak-spots (ranking over full history).
"""

import uuid

import pytest

from app.database import async_session_factory
from app.models.story import Story
from app.models.user import User

CLEAN_TEXT = (
    "Rebuilt the assistant with 65 permission-checked tools across 60 reports "
    "and 80 documents, cutting response time from 60 seconds to 7 seconds."
)
DRIFT_TEXT = "Rebuilt the assistant and made it much faster and cheaper."


async def _make_user_with_story(facts_used=("ai_assistant_tools_reports_docs",)):
    """Create a user plus one story; returns (user_id, story_id)."""
    async with async_session_factory() as db:
        user = User(
            email=f"weakspots_{uuid.uuid4().hex[:8]}@example.com",
            display_name="Weak Spots",
            password_hash="",
        )
        db.add(user)
        await db.flush()
        story = Story(
            user_id=user.id,
            title="Assistant story",
            competencies=["Impact", "Scope & Influence"],
            full_version="A long enough full version of the story for tests.",
            facts_used=list(facts_used),
            current_rating="Shaky",
            source="test",
        )
        db.add(story)
        await db.flush()
        await db.commit()
        return str(user.id), str(story.id)


async def _cleanup_user(user_id):
    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_id))
        if user is not None:
            await db.delete(user)
            await db.commit()


@pytest.mark.asyncio
async def test_post_attempt_records_flag_and_moves_rating(client):
    """Clean attempt unflagged; drifted attempt flagged; rating follows."""
    user_id, story_id = await _make_user_with_story()
    try:
        r1 = await client.post(
            f"/api/v1/stories/{story_id}/attempts",
            json={"attempt_text": CLEAN_TEXT, "rating_after": "Nailed it", "score": 4.5},
        )
        assert r1.status_code == 201
        assert r1.json()["consistency_flagged"] is False
        assert r1.json()["score"] == 4.5

        r2 = await client.post(
            f"/api/v1/stories/{story_id}/attempts",
            json={"attempt_text": DRIFT_TEXT, "rating_after": "Solid"},
        )
        assert r2.status_code == 201
        body = r2.json()
        assert body["consistency_flagged"] is True
        assert body["mismatched_facts"] == ["ai_assistant_tools_reports_docs"]

        async with async_session_factory() as db:
            story = await db.get(Story, uuid.UUID(story_id))
            assert story.current_rating == "Solid"
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_post_attempt_unknown_story_returns_404(client):
    response = await client.post(
        f"/api/v1/stories/{uuid.uuid4()}/attempts",
        json={"attempt_text": CLEAN_TEXT, "rating_after": "Solid"},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_weak_spots_ranks_weakest_first_across_history(client):
    """A Shaky story outranks a Nailed-it story; competencies aggregate."""
    user_id, story_id = await _make_user_with_story()
    try:
        async with async_session_factory() as db:
            strong = Story(
                user_id=uuid.UUID(user_id),
                title="Strong story",
                competencies=["Communication"],
                full_version="Another long enough full version for tests.",
                facts_used=[],
                current_rating="Nailed it",
                source="test",
            )
            db.add(strong)
            await db.flush()
            for text, rating in [(DRIFT_TEXT, "Shaky"), (CLEAN_TEXT, "Solid")]:
                await client.post(
                    f"/api/v1/stories/{story_id}/attempts",
                    json={"attempt_text": text, "rating_after": rating},
                )
            await db.commit()

        response = await client.get(f"/api/v1/users/{user_id}/weak-spots")
        assert response.status_code == 200
        body = response.json()
        assert body["stories"][0]["title"] == "Assistant story"
        assert body["stories"][0]["effective_rating"] == "Solid"
        assert body["stories"][0]["attempts"] == 2
        assert body["stories"][0]["flags"] == 1
        by_comp = {c["competency"]: c for c in body["competencies"]}
        assert by_comp["Impact"]["stories"] == 1
        assert by_comp["Communication"]["avg_rank"] == 2.0
    finally:
        # Stories and attempts cascade-delete with the user.
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_weak_spots_unknown_user_returns_404(client):
    response = await client.get(f"/api/v1/users/{uuid.uuid4()}/weak-spots")
    assert response.status_code == 404
