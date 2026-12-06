"""
API tests for the adaptive tonight's set (Stage 4, Evening 2).

Each pick must carry a one-line reason; the set blends weakest stories,
role gaps, and one stale story without repeats.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.database import async_session_factory
from app.models.job_description import JobDescription
from app.models.skill_gap import SkillGap
from app.models.story import Story, StoryAttempt
from app.models.user import User


async def _make_user(email_prefix="tonight"):
    async with async_session_factory() as db:
        user = User(
            email=f"{email_prefix}_{uuid.uuid4().hex[:8]}@example.com",
            display_name="Tonight",
            password_hash="",
        )
        db.add(user)
        await db.flush()
        await db.commit()
        return str(user.id)


async def _make_story(user_id, title, rating, competencies, full_version):
    async with async_session_factory() as db:
        story = Story(
            user_id=uuid.UUID(user_id),
            title=title,
            competencies=competencies,
            full_version=full_version,
            facts_used=[],
            current_rating=rating,
            source="test",
        )
        db.add(story)
        await db.flush()
        await db.commit()
        return str(story.id)


async def _make_attempt(story_id, rating, days_ago=0, flagged=False):
    async with async_session_factory() as db:
        attempt = StoryAttempt(
            story_id=uuid.UUID(story_id),
            rating_after=rating,
            score_snapshot={"attempt_text": "probe"},
            consistency_flagged=flagged,
            created_at=datetime.now(tz=timezone.utc).replace(tzinfo=None) - timedelta(days=days_ago),  # noqa: UP017
        )
        db.add(attempt)
        await db.flush()
        await db.commit()


async def _make_jd_with_gap(user_id, skill_name):
    async with async_session_factory() as db:
        jd = JobDescription(
            user_id=uuid.UUID(user_id),
            raw_text="We need strong ETL pipelines and data validation experience.",
            role_title="Data Analyst",
            required_skills=["ETL pipelines"],
        )
        db.add(jd)
        await db.flush()
        db.add(
            SkillGap(
                job_description_id=jd.id,
                user_id=uuid.UUID(user_id),
                skill_name=skill_name,
                match_type="gap",
                confidence_score=0.9,
            )
        )
        await db.commit()
        return str(jd.id)


async def _cleanup_user(user_id):
    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_id))
        if user is not None:
            await db.delete(user)
            await db.commit()


@pytest.mark.asyncio
async def test_tonights_set_blends_weak_and_stale(client):
    """Weakest story first, stale story included, every pick has a reason."""
    user_id = await _make_user()
    try:
        weak_id = await _make_story(
            user_id, "Weak ETL story", "Shaky", ["Impact"], "Owned ETL pipelines and data validation end to end."
        )
        stale_id = await _make_story(
            user_id, "Stale dashboard story", "Solid", ["Communication"], "Built dashboards for managers weekly."
        )
        strong_id = await _make_story(
            user_id, "Strong story", "Nailed it", ["Ambiguity"], "Shipped the release on the sprint plan."
        )
        await _make_attempt(stale_id, "Solid", days_ago=10)
        await _make_attempt(strong_id, "Nailed it", days_ago=1)

        response = await client.get(f"/api/v1/users/{user_id}/tonights-set?size=4")
        assert response.status_code == 200
        body = response.json()
        assert body["role_title"] is None
        picks = body["picks"]
        assert len(picks) == 3
        assert picks[0]["story_id"] == weak_id
        assert all(p["reason"].strip() for p in picks)
        assert len({p["story_id"] for p in picks}) == 3
        stale_pick = next(p for p in picks if p["story_id"] == stale_id)
        assert stale_pick["reason"] == "Untouched for 10 days."
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_tonights_set_includes_role_gap_pick(client):
    """A story matching a JD gap is picked with the skill and role named."""
    user_id = await _make_user()
    try:
        await _make_story(
            user_id, "Weak ETL story", "Shaky", ["Impact"], "Owned ETL pipelines and data validation end to end."
        )
        await _make_story(user_id, "Other story", "Solid", ["Communication"], "Wrote weekly status updates.")
        jd_id = await _make_jd_with_gap(user_id, "ETL pipelines")

        response = await client.get(f"/api/v1/users/{user_id}/tonights-set?jd_id={jd_id}&size=4")
        assert response.status_code == 200
        body = response.json()
        assert body["role_title"] == "Data Analyst"
        gap_picks = [p for p in body["picks"] if "ETL pipelines" in p["reason"]]
        assert len(gap_picks) == 1
        assert "Data Analyst" in gap_picks[0]["reason"]
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_tonights_set_empty_for_storyless_user(client):
    response = await client.post(
        "/api/v1/users",
        json={"email": f"empty_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Empty"},
    )
    user_id = response.json()["id"]
    try:
        response = await client.get(f"/api/v1/users/{user_id}/tonights-set")
        assert response.status_code == 200
        assert response.json() == {"picks": [], "role_title": None}
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_tonights_set_unknown_jd_returns_404(client):
    user_id = await _make_user()
    try:
        await _make_story(user_id, "Lonely story", "Shaky", ["Impact"], "Did the thing end to end.")
        response = await client.get(f"/api/v1/users/{user_id}/tonights-set?jd_id={uuid.uuid4()}")
        assert response.status_code == 404
    finally:
        await _cleanup_user(user_id)
