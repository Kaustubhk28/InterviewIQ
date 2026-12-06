"""
Tests for delivery metrics (Stage 5, Evening 3).

Unit tests pin the WPM math and filler counting; API tests prove metrics
ride along on attempts and surface as per-story trends.
"""

import uuid

import pytest
from sqlalchemy.future import select

from app.database import async_session_factory
from app.models.story import Story
from app.models.user import User
from app.services.delivery_service import compute_delivery_metrics, count_fillers


def test_count_fillers_case_insensitive_multiword():
    counts = count_fillers("Um, I mean it was, you know, basically fine.")
    assert counts == {"um": 1, "i mean": 1, "you know": 1, "basically": 1}


def test_count_fillers_respects_word_boundaries():
    # "likely" never matches, but a legitimate verb "like" does — documented heuristic limit.
    assert count_fillers("I like this likely outcome.") == {"like": 1}
    assert count_fillers("It was like, really good.") == {"like": 1}


def test_compute_wpm_math():
    words_120 = "word " * 120
    assert compute_delivery_metrics(words_120.strip(), 60.0)["wpm"] == 120.0
    assert compute_delivery_metrics(words_120.strip(), None)["wpm"] is None
    assert compute_delivery_metrics("", 60.0)["wpm"] == 0.0


async def _make_user_with_story(client):
    response = await client.post(
        "/api/v1/users",
        json={"email": f"delivery_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Delivery"},
    )
    user_id = response.json()["id"]
    async with async_session_factory() as db:
        db.add(
            Story(
                user_id=uuid.UUID(user_id),
                title="Delivery story",
                competencies=["Impact"],
                full_version="A long enough full version of the story for tests.",
                facts_used=[],
                current_rating="Solid",
                source="test",
            )
        )
        await db.commit()
        story = (await db.execute(select(Story).where(Story.user_id == uuid.UUID(user_id)))).scalar_one()
        return user_id, str(story.id)


async def _cleanup_user(user_id):
    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_id))
        if user is not None:
            await db.delete(user)
            await db.commit()


@pytest.mark.asyncio
async def test_attempt_with_duration_stores_wpm_and_trend_averages(client):
    """Two timed attempts: per-attempt wpm plus trend averages."""
    user_id, story_id = await _make_user_with_story(client)
    try:
        first_text = ("word " * 120).strip() + " um um"
        r1 = await client.post(
            f"/api/v1/stories/{story_id}/attempts",
            json={"attempt_text": first_text, "rating_after": "Solid", "duration_seconds": 60.0},
        )
        assert r1.status_code == 201
        assert r1.json()["wpm"] == 122.0
        assert r1.json()["filler_count"] == 2

        second_text = ("word " * 60).strip()
        r2 = await client.post(
            f"/api/v1/stories/{story_id}/attempts",
            json={"attempt_text": second_text, "rating_after": "Nailed it", "duration_seconds": 60.0},
        )
        assert r2.json()["wpm"] == 60.0

        trend = await client.get(f"/api/v1/stories/{story_id}/delivery-trend")
        assert trend.status_code == 200
        body = trend.json()
        assert [p["wpm"] for p in body["attempts"]] == [122.0, 60.0]
        assert body["avg_wpm"] == 91.0
        assert body["avg_filler_count"] == 1.0
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_attempt_without_duration_has_null_wpm(client):
    """Typed-style attempts (no duration) still count fillers."""
    user_id, story_id = await _make_user_with_story(client)
    try:
        response = await client.post(
            f"/api/v1/stories/{story_id}/attempts",
            json={"attempt_text": "Basically I built the thing, uh, end to end.", "rating_after": "Solid"},
        )
        assert response.status_code == 201
        assert response.json()["wpm"] is None
        assert response.json()["filler_count"] == 2
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_delivery_trend_unknown_story_returns_404(client):
    response = await client.get(f"/api/v1/stories/{uuid.uuid4()}/delivery-trend")
    assert response.status_code == 404
