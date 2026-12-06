"""
Tests for the voice WebSocket flow (Stage 5, Evening 2).

The endpoint function is driven directly with a stub WebSocket — no server
needed. Claude scoring is mocked. Proves a spoken transcript travels the
exact same scoring and consistency path as typed text.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import WebSocketDisconnect
from sqlalchemy.future import select

from app.api.v1.voice import camera_session, voice_session
from app.database import async_session_factory
from app.models.answer import Answer
from app.models.question import Question
from app.models.session_question import SessionQuestion
from app.models.story import Story
from app.models.user import User
from app.services.claude_service import ClaudeAPIError
from app.services.story_service import get_canonical_facts, record_story_attempt

_MOCK_QUESTIONS = [
    {
        "question_text": "Tell me about a time you automated manual work.",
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

# Wrong resume number: 900 matches none of the canonical S10 numbers (18, 1350, 2026, 20).
DRIFT_TRANSCRIPT = (
    "At Starmark I built a letter tool that generated 900 letters and saved the team a lot of hours every single week."
)


class StubWebSocket:
    """Minimal WebSocket double: queued frames in, recorded frames out."""

    def __init__(self, incoming):
        self._incoming = list(incoming)
        self.sent = []
        self.accepted = False
        self.close_code = None
        self.close_reason = None

    async def accept(self):
        self.accepted = True

    async def receive_json(self):
        if not self._incoming:
            raise WebSocketDisconnect()
        return self._incoming.pop(0)

    async def send_json(self, data):
        self.sent.append(data)

    async def close(self, code=1000, reason=""):
        self.close_code = code
        self.close_reason = reason


async def _make_voice_user(client, prefix="voice", rung="voice"):
    response = await client.post(
        "/api/v1/users",
        json={"email": f"{prefix}_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Voice"},
    )
    user_id = response.json()["id"]
    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_id))
        user.current_rung = rung
        await db.commit()
    return user_id


async def _start_session(client, user_id, n_questions=1):
    session_id = (await client.post("/api/v1/sessions", json={"user_id": user_id, "persona": "jordan"})).json()["id"]
    questions = (
        _MOCK_QUESTIONS
        if n_questions == 1
        else [
            {**_MOCK_QUESTIONS[0], "question_text": f"Tell me about a time you handled thing number {i}."}
            for i in range(n_questions)
        ]
    )
    with patch(
        "app.services.interview_service.generate_behavioral_questions",
        new=AsyncMock(return_value=questions),
    ):
        start = await client.post(f"/api/v1/sessions/{session_id}/start")
    assert start.status_code == 200
    return session_id


async def _cleanup_user(user_id):
    async with async_session_factory() as db:
        user = await db.get(User, uuid.UUID(user_id))
        if user is not None:
            await db.delete(user)
            await db.flush()
        await db.execute(
            Question.__table__.delete().where(
                ~Question.id.in_(SessionQuestion.__table__.select().with_only_columns(SessionQuestion.question_id))
            )
        )
        await db.commit()


@pytest.mark.asyncio
async def test_voice_full_loop_scores_and_completes(client):
    """Chunks stream, final scores via the typed path, session completes."""
    user_id = await _make_voice_user(client)
    try:
        session_id = await _start_session(client, user_id)
        stub = StubWebSocket(
            [
                {"type": "chunk", "text": "At Starmark I built a letter tool"},
                {"type": "chunk", "text": "that generated many letters."},
                {"type": "final", "text": ""},
            ]
        )
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(return_value=_MOCK_SCORE),
        ):
            await voice_session(stub, uuid.UUID(session_id))
        assert stub.accepted
        assert stub.sent[0]["type"] == "question"
        assert stub.sent[0]["question_text"] == _MOCK_QUESTIONS[0]["question_text"]
        result = next(m for m in stub.sent if m["type"] == "result")
        assert result["total_score"] == 72.0
        assert result["session_complete"] is True
        assert stub.close_code == 1000
        async with async_session_factory() as db:
            answer = await db.get(Answer, uuid.UUID(result["answer_id"]))
            assert answer.answer_mode == "voice"
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_voice_wrong_number_flagged_like_typed(client):
    """A spoken wrong number flags exactly as the same typed text."""
    user_id = await _make_voice_user(client)
    try:
        async with async_session_factory() as db:
            db.add(
                Story(
                    user_id=uuid.UUID(user_id),
                    title="Letter tool story",
                    competencies=["Impact"],
                    full_version="Built a letter tool generating many letters.",
                    facts_used=["letter_tool_types", "letters_generated", "dashboards_letter_tool_time_saved"],
                    current_rating="Shaky",
                    source="test",
                )
            )
            await db.commit()
        session_id = await _start_session(client, user_id)
        stub = StubWebSocket([{"type": "final", "text": DRIFT_TRANSCRIPT}])
        facts = get_canonical_facts()
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(return_value=_MOCK_SCORE),
        ):
            await voice_session(stub, uuid.UUID(session_id))
        result = next(m for m in stub.sent if m["type"] == "result")

        async with async_session_factory() as db:
            story = (await db.execute(select(Story).where(Story.user_id == uuid.UUID(user_id)))).scalar_one()
            spoken = await record_story_attempt(
                db, story.id, DRIFT_TRANSCRIPT, "Solid", facts, answer_id=uuid.UUID(result["answer_id"])
            )
            typed = await record_story_attempt(db, story.id, DRIFT_TRANSCRIPT, "Solid", facts)
            assert spoken.consistency_flagged is True
            assert spoken.score_snapshot["mismatched_facts"] == typed.score_snapshot["mismatched_facts"] != []
            assert spoken.answer_id == uuid.UUID(result["answer_id"])
            await db.commit()
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_voice_gated_below_voice_rung(client):
    """Typing-rung users are turned away at connect."""
    response = await client.post(
        "/api/v1/users",
        json={"email": f"typist_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Typist"},
    )
    user_id = response.json()["id"]
    try:
        session_id = await _start_session(client, user_id)
        stub = StubWebSocket([])
        await voice_session(stub, uuid.UUID(session_id))
        assert stub.close_code == 4422
        assert "voice rung" in stub.close_reason
        assert not [m for m in stub.sent if m["type"] == "question"]
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_voice_unknown_session_closes_404(client):
    stub = StubWebSocket([])
    await voice_session(stub, uuid.uuid4())
    assert stub.close_code == 4404


@pytest.mark.asyncio
async def test_camera_full_loop_stores_video_mode(client):
    """Camera rung streams like voice; answers persist as video, never video bytes."""
    user_id = await _make_voice_user(client, prefix="camera", rung="camera")
    try:
        session_id = await _start_session(client, user_id)
        stub = StubWebSocket(
            [
                {"type": "chunk", "text": "At Starmark I built a letter tool"},
                {"type": "final", "text": "At Starmark I built a letter tool that generated many letters weekly."},
            ]
        )
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(return_value=_MOCK_SCORE),
        ):
            await camera_session(stub, uuid.UUID(session_id))
        assert stub.sent[0]["type"] == "question"
        result = next(m for m in stub.sent if m["type"] == "result")
        assert result["session_complete"] is True
        assert stub.close_code == 1000
        async with async_session_factory() as db:
            answer = await db.get(Answer, uuid.UUID(result["answer_id"]))
            assert answer.answer_mode == "video"
            assert isinstance(answer.answer_text, str)
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_stream_next_question_serializes_over_the_wire(client):
    """With 2+ questions, the result's next_question must be JSON-safe."""
    user_id = await _make_voice_user(client, prefix="wire", rung="camera")
    try:
        session_id = await _start_session(client, user_id, n_questions=2)
        stub = StubWebSocket(
            [
                {"type": "final", "text": "At Starmark I built a letter tool that generated many letters weekly."},
                {"type": "final", "text": "At Starmark I rebuilt a pipeline with checks that caught bad files daily."},
            ]
        )
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(return_value=_MOCK_SCORE),
        ):
            await camera_session(stub, uuid.UUID(session_id))
        results = [m for m in stub.sent if m["type"] == "result"]
        assert len(results) == 2
        assert results[0]["session_complete"] is False
        assert results[0]["next_question"]["position"] == 2
        assert isinstance(results[0]["next_question"]["session_question_id"], str)
        assert results[1]["session_complete"] is True
        assert stub.close_code == 1000
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_camera_gated_below_camera_rung(client):
    """Voice-rung users are turned away from the camera stream."""
    user_id = await _make_voice_user(client, prefix="camgate", rung="voice")
    try:
        session_id = await _start_session(client, user_id)
        stub = StubWebSocket([])
        await camera_session(stub, uuid.UUID(session_id))
        assert stub.close_code == 4422
        assert "camera rung" in stub.close_reason
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_camera_unknown_session_closes_404(client):
    stub = StubWebSocket([])
    await camera_session(stub, uuid.uuid4())
    assert stub.close_code == 4404


@pytest.mark.asyncio
async def test_voice_short_transcript_rejected_then_continues(client):
    """A too-short final gets an error frame; the next final still scores."""
    user_id = await _make_voice_user(client)
    try:
        session_id = await _start_session(client, user_id)
        stub = StubWebSocket(
            [
                {"type": "final", "text": "too short"},
                {"type": "final", "text": "At Starmark I built a letter tool that generated many letters weekly."},
            ]
        )
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(return_value=_MOCK_SCORE),
        ):
            await voice_session(stub, uuid.UUID(session_id))
        assert stub.sent[1]["type"] == "error"
        assert next(m for m in stub.sent if m["type"] == "result")["total_score"] == 72.0
    finally:
        await _cleanup_user(user_id)


@pytest.mark.asyncio
async def test_voice_scoring_failure_sends_error_and_continues(client):
    """A Claude failure surfaces as an error frame without killing the call."""
    user_id = await _make_voice_user(client)
    try:
        session_id = await _start_session(client, user_id)
        stub = StubWebSocket(
            [
                {"type": "final", "text": "At Starmark I built a letter tool that generated many letters weekly."},
                {"type": "final", "text": "At Starmark I built a letter tool that generated many letters weekly."},
            ]
        )
        with patch(
            "app.services.interview_service.score_behavioral_answer",
            new=AsyncMock(side_effect=[ClaudeAPIError("boom"), _MOCK_SCORE]),
        ):
            await voice_session(stub, uuid.UUID(session_id))
        assert stub.sent[1]["type"] == "error"
        assert "scoring failed" in stub.sent[1]["detail"]
        assert next(m for m in stub.sent if m["type"] == "result")["total_score"] == 72.0
    finally:
        await _cleanup_user(user_id)
