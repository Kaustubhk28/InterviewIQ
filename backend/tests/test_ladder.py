"""
API tests for the confidence ladder (Stage 5, Evening 1).

Covers ladder state, earned advancement, free step-downs, and answer-mode
gating by rung. Claude calls are mocked at the service layer.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from app.database import async_session_factory
from app.models.answer import Answer
from app.models.session_question import SessionQuestion
from app.models.story import Story
from app.models.user import User

_MOCK_QUESTIONS = [
    {
        "question_text": "Tell me about a time you handled pressure well.",
        "category": "behavioral_universal",
        "subcategory": "execution",
        "difficulty": 3,
        "expected_format": "STAR",
        "sample_answer": "Situation, task, action, result.",
    }
]

_MOCK_SCORE = {
    "score_ambiguity": 4,
    "score_scope_influence": 3,
    "score_execution": 4,
    "score_communication": 4,
    "score_impact": 3,
    "total_score": 72.0,
    "star_detected": True,
    "star_quality": {},
    "feedback_text": "Solid answer.",
    "improvement_suggestion": "Add numbers.",
    "rewrite_example": "Rewritten example.",
}


async def _make_user(client, prefix="ladder"):
    response = await client.post(
        "/api/v1/users",
        json={"email": f"{prefix}_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Ladder"},
    )
    assert response.status_code == 201
    return response.json()["id"]


async def _make_stories(user_id, ratings):
    async with async_session_factory() as db:
        for i, rating in enumerate(ratings):
            db.add(
                Story(
                    user_id=uuid.UUID(user_id),
                    title=f"Ladder story {i}",
                    competencies=["Impact"],
                    full_version="A long enough full version of the story for tests.",
                    facts_used=[],
                    current_rating=rating,
                    source="test",
                )
            )
        await db.commit()


async def _cleanup_user(user_id):
    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_id))
        if user is not None:
            await db.delete(user)
            await db.commit()


async def _start_session(client, user_id):
    session_id = (await client.post("/api/v1/sessions", json={"user_id": user_id, "persona": "jordan"})).json()["id"]
    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new=AsyncMock(return_value=_MOCK_QUESTIONS),
    ):
        start = await client.post(f"/api/v1/sessions/{session_id}/start")
    assert start.status_code == 200
    return session_id, start.json()["first_question"]["session_question_id"]


@pytest.mark.asyncio
async def test_ladder_defaults_to_typing_with_open_criteria(client):
    """New profiles start on typing with all criteria visible."""
    user_id = await _make_user(client)
    try:
        response = await client.get(f"/api/v1/users/{user_id}/ladder")
        assert response.status_code == 200
        body = response.json()
        assert body["current_rung"] == "typing"
        assert body["rung_advanced_at"] is None
        assert body["allowed_modes"] == ["text"]
        assert [c["rung"] for c in body["criteria"]] == ["typing", "voice", "camera"]
        assert all(c["changes"].strip() and c["advance_when"].strip() for c in body["criteria"])
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_advance_to_voice_blocked_by_shaky_story(client):
    """Content gate: a Shaky story blocks the voice rung."""
    user_id = await _make_user(client)
    try:
        await _make_stories(user_id, ["Shaky", "Solid"])
        response = await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "voice"})
        assert response.status_code == 422
        assert "below Solid" in response.json()["detail"]
        assert (await client.get(f"/api/v1/users/{user_id}/ladder")).json()["current_rung"] == "typing"
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_advance_to_voice_when_all_solid(client):
    """All stories Solid+ earns the voice rung with a timestamp."""
    user_id = await _make_user(client)
    try:
        await _make_stories(user_id, ["Solid", "Nailed it"])
        response = await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "voice"})
        assert response.status_code == 200
        body = response.json()
        assert body["current_rung"] == "voice"
        assert body["rung_advanced_at"] is not None
        assert set(body["allowed_modes"]) == {"text", "voice"}
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_advance_skips_a_rung_rejected(client):
    """Typing cannot jump straight to camera."""
    user_id = await _make_user(client)
    try:
        await _make_stories(user_id, ["Solid"])
        response = await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "camera", "confirm": True})
        assert response.status_code == 422
        assert "one rung at a time" in response.json()["detail"]
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_camera_rung_needs_explicit_choice(client):
    """Voice to camera requires confirm=true."""
    user_id = await _make_user(client)
    try:
        await _make_stories(user_id, ["Solid"])
        assert (await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "voice"})).status_code == 200
        denied = await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "camera"})
        assert denied.status_code == 422
        allowed = await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "camera", "confirm": True})
        assert allowed.status_code == 200
        assert allowed.json()["current_rung"] == "camera"
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_stepping_down_is_always_allowed(client):
    """Stepping back down has no gate, even with Shaky stories."""
    user_id = await _make_user(client)
    try:
        await _make_stories(user_id, ["Shaky", "Solid"])
        await _make_stories(user_id, ["Solid"])
        async with async_session_factory() as db:
            user = await db.get(User, uuid.UUID(user_id))
            user.current_rung = "camera"
            await db.commit()
        response = await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "typing"})
        assert response.status_code == 200
        assert response.json()["current_rung"] == "typing"
        assert response.json()["allowed_modes"] == ["text"]
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_voice_answer_gated_on_typing_rung(client):
    """Voice answers 422 on typing; text always passes."""
    user_id = await _make_user(client)
    try:
        session_id, sq_id = await _start_session(client, user_id)
        voice = await client.post(
            f"/api/v1/sessions/{session_id}/answers",
            json={"session_question_id": sq_id, "answer_text": "A spoken-length answer here.", "answer_mode": "voice"},
        )
        assert voice.status_code == 422
        assert "voice rung" in voice.json()["detail"]
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(return_value=_MOCK_SCORE),
        ):
            text = await client.post(
                f"/api/v1/sessions/{session_id}/answers",
                json={"session_question_id": sq_id, "answer_text": "A typed-length answer here."},
            )
        assert text.status_code == 200
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_voice_answer_allowed_on_voice_rung_and_persisted(client):
    """After earning voice, spoken answers score and persist their mode."""
    user_id = await _make_user(client)
    try:
        await _make_stories(user_id, ["Solid"])
        assert (await client.post(f"/api/v1/users/{user_id}/ladder", json={"target_rung": "voice"})).status_code == 200
        session_id, sq_id = await _start_session(client, user_id)
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(return_value=_MOCK_SCORE),
        ):
            response = await client.post(
                f"/api/v1/sessions/{session_id}/answers",
                json={
                    "session_question_id": sq_id,
                    "answer_text": "A spoken-length answer here.",
                    "answer_mode": "voice",
                },
            )
        assert response.status_code == 200
        async with async_session_factory() as db:
            answer = await db.get(Answer, uuid.UUID(response.json()["answer_id"]))
            assert answer.answer_mode == "voice"
        async with async_session_factory() as db:
            sq = await db.get(SessionQuestion, uuid.UUID(sq_id))
            assert sq is not None
    finally:
        await _cleanup_user(user_id)
