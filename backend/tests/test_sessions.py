"""
Tests for interview session endpoints.

Session lifecycle: create → start → answer × 5 → complete → summary.
All Claude calls are mocked at the service layer using AsyncMock.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

_MOCK_QUESTIONS = [
    {
        "question_text": f"Tell me about a time you handled question {i}.",
        "category": "behavioral_universal",
        "subcategory": "execution",
        "difficulty": 3,
        "expected_format": "STAR",
        "sample_answer": "Strong answer outlines situation, task, action, result.",
    }
    for i in range(1, 6)
]

_MOCK_SCORE = {
    "score_ambiguity": 4,
    "score_scope_influence": 3,
    "score_execution": 4,
    "score_communication": 4,
    "score_impact": 3,
    "total_score": 72.0,
    "star_detected": True,
    "star_quality": {"situation": True, "task": True, "action": True, "result": True},
    "feedback_text": "Good STAR structure with clear actions.",
    "improvement_suggestion": "Quantify the impact more explicitly.",
    "rewrite_example": "In Q3 2023, I led a migration that reduced query latency by 40%...",
}

_MOCK_SUMMARY = {
    "strengths": ["Clear execution", "Good communication"],
    "improvements": ["Add more quantified impact", "Expand on stakeholder influence"],
    "predicted_readiness_msg": "~1-2 more sessions to reach interview-ready level",
}


async def _create_user(client, prefix: str = "test") -> str:
    """Create a user with a unique email to avoid collisions across test runs."""
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"
    resp = await client.post(
        "/api/v1/users", json={"email": email, "display_name": "Test"}
    )
    assert resp.status_code == 201
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# POST /api/v1/sessions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_session_returns_201(client):
    """Valid POST /sessions returns 201 with status='setup'."""
    user_id = await _create_user(client, "sess_create")
    resp = await client.post(
        "/api/v1/sessions",
        json={"user_id": user_id, "persona": "jordan", "confidence_level": "3"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "setup"
    assert data["interview_type"] == "behavioral"
    assert data["persona"] == "jordan"
    assert data["user_id"] == user_id


@pytest.mark.asyncio
async def test_create_session_nonexistent_user_returns_404(client):
    """Creating a session for a nonexistent user returns 404."""
    resp = await client.post(
        "/api/v1/sessions",
        json={"user_id": str(uuid.uuid4())},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_session_nonexistent_jd_returns_404(client):
    """Creating a session with a nonexistent jd_id returns 404."""
    user_id = await _create_user(client, "sess_badjd")
    resp = await client.post(
        "/api/v1/sessions",
        json={"user_id": user_id, "jd_id": str(uuid.uuid4())},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# POST /api/v1/sessions/{id}/start
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_start_session_returns_first_question(client):
    """Starting a session generates questions and returns first question text."""
    user_id = await _create_user(client, "sess_start")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
    ) as mock_gen:
        mock_gen.return_value = _MOCK_QUESTIONS

        resp = await client.post(f"/api/v1/sessions/{session_id}/start")

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "active"
    assert data["session_id"] == session_id
    assert "first_question" in data
    assert data["first_question"]["position"] == 1
    assert "question_text" in data["first_question"]
    assert "session_question_id" in data["first_question"]


@pytest.mark.asyncio
async def test_start_already_started_session_returns_409(client):
    """Starting an already-active session returns 409."""
    user_id = await _create_user(client, "sess_restart")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        await client.post(f"/api/v1/sessions/{session_id}/start")
        resp = await client.post(f"/api/v1/sessions/{session_id}/start")

    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_start_nonexistent_session_returns_404(client):
    """Starting a nonexistent session returns 404."""
    resp = await client.post(f"/api/v1/sessions/{uuid.uuid4()}/start")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# POST /api/v1/sessions/{id}/answers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_submit_answer_returns_score_and_next_question(client):
    """Submitting an answer returns scores, feedback, and the next question."""
    user_id = await _create_user(client, "sess_answer")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        start_resp = await client.post(f"/api/v1/sessions/{session_id}/start")

    first_sq_id = start_resp.json()["first_question"]["session_question_id"]

    with patch(
        "app.services.interview_service.score_behavioral_answer",
        new_callable=AsyncMock,
        return_value=_MOCK_SCORE,
    ):
        resp = await client.post(
            f"/api/v1/sessions/{session_id}/answers",
            json={
                "session_question_id": first_sq_id,
                "answer_text": "In my previous role I led a migration project...",
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["total_score"] == 72.0
    assert data["star_detected"] is True
    assert data["session_complete"] is False
    assert data["next_question"] is not None
    assert data["next_question"]["position"] == 2


@pytest.mark.asyncio
async def test_submit_last_answer_signals_session_complete(client):
    """After submitting the 5th answer, session_complete=True and next_question=None."""
    user_id = await _create_user(client, "sess_complete")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        start_resp = await client.post(f"/api/v1/sessions/{session_id}/start")

    current_sq_id = start_resp.json()["first_question"]["session_question_id"]

    with patch(
        "app.services.interview_service.score_behavioral_answer",
        new_callable=AsyncMock,
        return_value=_MOCK_SCORE,
    ):
        for i in range(5):
            resp = await client.post(
                f"/api/v1/sessions/{session_id}/answers",
                json={
                    "session_question_id": current_sq_id,
                    "answer_text": f"My answer for question {i + 1} with enough detail.",
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            if i < 4:
                current_sq_id = data["next_question"]["session_question_id"]

    assert data["session_complete"] is True
    assert data["next_question"] is None


@pytest.mark.asyncio
async def test_submit_answer_wrong_session_returns_404(client):
    """Submitting an answer with a session_question_id from another session returns 404."""
    user_id = await _create_user(client, "sess_wrongsq")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        await client.post(f"/api/v1/sessions/{session_id}/start")

    resp = await client.post(
        f"/api/v1/sessions/{session_id}/answers",
        json={
            "session_question_id": str(uuid.uuid4()),
            "answer_text": "Some answer text here.",
        },
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_submit_duplicate_answer_returns_409(client):
    """Submitting an answer for an already-answered question returns 409."""
    user_id = await _create_user(client, "sess_dupanswer")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        start_resp = await client.post(f"/api/v1/sessions/{session_id}/start")

    sq_id = start_resp.json()["first_question"]["session_question_id"]

    with patch(
        "app.services.interview_service.score_behavioral_answer",
        new_callable=AsyncMock,
        return_value=_MOCK_SCORE,
    ):
        await client.post(
            f"/api/v1/sessions/{session_id}/answers",
            json={"session_question_id": sq_id, "answer_text": "First answer attempt."},
        )
        resp = await client.post(
            f"/api/v1/sessions/{session_id}/answers",
            json={"session_question_id": sq_id, "answer_text": "Second attempt."},
        )

    assert resp.status_code == 409


# ---------------------------------------------------------------------------
# POST /api/v1/sessions/{id}/complete
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complete_session_returns_summary(client):
    """After all 5 answers, complete returns executive_summary and overall_score."""
    user_id = await _create_user(client, "sess_finish")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        start_resp = await client.post(f"/api/v1/sessions/{session_id}/start")

    current_sq_id = start_resp.json()["first_question"]["session_question_id"]

    with patch(
        "app.services.interview_service.score_behavioral_answer",
        new_callable=AsyncMock,
        return_value=_MOCK_SCORE,
    ):
        for i in range(5):
            resp = await client.post(
                f"/api/v1/sessions/{session_id}/answers",
                json={
                    "session_question_id": current_sq_id,
                    "answer_text": f"Detailed answer for question {i + 1}.",
                },
            )
            data = resp.json()
            if i < 4:
                current_sq_id = data["next_question"]["session_question_id"]

    with patch(
        "app.services.interview_service.generate_session_summary",
        new_callable=AsyncMock,
        return_value=_MOCK_SUMMARY,
    ):
        complete_resp = await client.post(f"/api/v1/sessions/{session_id}/complete")

    assert complete_resp.status_code == 200
    data = complete_resp.json()
    assert data["overall_score"] == 72.0
    assert data["executive_summary"]["strengths"] == ["Clear execution", "Good communication"]
    assert len(data["questions"]) == 5


@pytest.mark.asyncio
async def test_complete_with_unanswered_questions_returns_422(client):
    """Completing a session with unanswered questions returns 422."""
    user_id = await _create_user(client, "sess_earlyfinish")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        await client.post(f"/api/v1/sessions/{session_id}/start")

    resp = await client.post(f"/api/v1/sessions/{session_id}/complete")
    assert resp.status_code == 422
    assert "not yet answered" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# GET /api/v1/sessions/{id}/summary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_summary_before_complete_returns_422(client):
    """GET /summary on an active session returns 422."""
    user_id = await _create_user(client, "sess_earlysum")
    create_resp = await client.post("/api/v1/sessions", json={"user_id": user_id})
    session_id = create_resp.json()["id"]

    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new_callable=AsyncMock,
        return_value=_MOCK_QUESTIONS,
    ):
        await client.post(f"/api/v1/sessions/{session_id}/start")

    resp = await client.get(f"/api/v1/sessions/{session_id}/summary")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_get_summary_nonexistent_session_returns_404(client):
    """GET /summary for a nonexistent session returns 404."""
    resp = await client.get(f"/api/v1/sessions/{uuid.uuid4()}/summary")
    assert resp.status_code == 404
