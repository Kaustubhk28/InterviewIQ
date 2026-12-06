"""
Voice and camera interview flows over WebSocket (Stage 5, Evenings 2+4).

No WebSocket setup existed, so Evening 2 laid the track: the browser records
locally (MediaRecorder) and transcribes on-device via the free Web Speech
API — no audio or paid transcription service is involved. Transcript chunks
stream here as JSON frames; the final transcript runs through
process_text_answer, the exact same scoring path as typed answers, so a
spoken wrong number is flagged exactly like a typed one (consistency is
checked downstream via POST /stories/{id}/attempts with the answer id).

Evening 4 adds the camera rung on the same protocol: video is captured and
stored locally only — the backend never receives video bytes, only the
transcript. Answer rows record answer_mode="video" so delivery trends can
tell camera sessions apart.

Protocol (all frames JSON):
  server -> {"type": "question", "session_question_id", "position",
             "question_text", "expected_format"}   (current unanswered question)
  client -> {"type": "chunk", "text": "..."}       (interim transcript; acked)
  client -> {"type": "final", "text": "..."}       (complete transcript)
  server -> {"type": "result", "answer_id", "total_score", "feedback_text",
             "wpm", "filler_count",
             "session_complete", "next_question" | null}
  server -> {"type": "error", "detail": "..."}      (then continues listening)
Close codes mirror HTTP: 4404 unknown session, 4422 not answerable or
below the rung the mode needs. 1000 on a completed session.
"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.future import select

from app.api.v1.sessions import process_text_answer
from app.database import async_session_factory
from app.models.answer import Answer
from app.models.question import Question
from app.models.session import Session
from app.models.session_question import SessionQuestion
from app.models.user import User
from app.services.claude_service import ClaudeAPIError, ClaudeParseError
from app.services.delivery_service import compute_delivery_metrics
from app.services.ladder_service import allowed_modes

logger = logging.getLogger(__name__)
router = APIRouter()


async def _current_question(db, session: Session) -> tuple[SessionQuestion, Question] | tuple[None, None]:
    """First unanswered question of a session, with its text."""
    sqs = (
        (
            await db.execute(
                select(SessionQuestion)
                .where(SessionQuestion.session_id == session.id)
                .order_by(SessionQuestion.position)
            )
        )
        .scalars()
        .all()
    )
    if not sqs:
        return None, None
    answered = {
        row
        for row in (
            await db.execute(
                select(Answer.session_question_id).where(Answer.session_question_id.in_([s.id for s in sqs]))
            )
        )
        .scalars()
        .all()
    }
    current = next((s for s in sqs if s.id not in answered), None)
    if current is None:
        return None, None
    question = (await db.execute(select(Question).where(Question.id == current.question_id))).scalar_one_or_none()
    if question is None:
        return None, None
    return current, question


@router.websocket("/sessions/{session_id}/voice")
async def voice_session(websocket: WebSocket, session_id: uuid.UUID) -> None:
    """Voice-rung stream: transcript chunks in, scored answers out."""
    await _run_stream(websocket, session_id, "voice")


@router.websocket("/sessions/{session_id}/camera")
async def camera_session(websocket: WebSocket, session_id: uuid.UUID) -> None:
    """Camera-rung stream: same protocol as voice, answers stored as video.

    Video itself is captured and kept locally only; the backend receives
    transcripts, never video bytes.
    """
    await _run_stream(websocket, session_id, "video")


async def _run_stream(websocket: WebSocket, session_id: uuid.UUID, mode: str) -> None:
    """Stream transcript chunks; score the final one like a typed answer."""
    needed_rung = "voice" if mode == "voice" else "camera"
    await websocket.accept()
    try:
        async with async_session_factory() as db:
            session = (await db.execute(select(Session).where(Session.id == session_id))).scalar_one_or_none()
            if session is None:
                await websocket.close(code=4404, reason="Session not found")
                return
            if session.status != "active":
                await websocket.close(code=4422, reason=f"Session is '{session.status}'")
                return
            user = (await db.execute(select(User).where(User.id == session.user_id))).scalar_one_or_none()
            rung = user.current_rung if user else "typing"
            if mode not in allowed_modes(rung):
                await websocket.close(
                    code=4422, reason=f"{mode.capitalize()} answers unlock on the {needed_rung} rung (currently {rung})"
                )
                return

            while True:
                sq, question = await _current_question(db, session)
                if sq is None or question is None:
                    await websocket.close(code=1000, reason="All questions answered")
                    return
                await websocket.send_json(
                    {
                        "type": "question",
                        "session_question_id": str(sq.id),
                        "position": sq.position,
                        "question_text": question.question_text,
                        "expected_format": question.expected_format,
                    }
                )

                transcript = ""
                started_at = None
                while True:
                    try:
                        frame = await websocket.receive_json()
                    except WebSocketDisconnect:
                        return
                    frame_type = frame.get("type") if isinstance(frame, dict) else None
                    if frame_type == "chunk":
                        if started_at is None:
                            started_at = datetime.now(tz=timezone.utc)  # noqa: UP017 — datetime.UTC missing in this runtime
                        transcript += str(frame.get("text", "")) + " "
                        await websocket.send_json({"type": "ack", "chars": len(transcript.strip())})
                    elif frame_type == "final":
                        text = str(frame.get("text") or transcript).strip()
                        if len(text) < 10:
                            await websocket.send_json(
                                {"type": "error", "detail": "Transcript too short (minimum 10 characters)."}
                            )
                            continue
                        break
                    else:
                        await websocket.send_json({"type": "error", "detail": "Send chunk or final frames."})

                now = datetime.now(tz=timezone.utc)  # noqa: UP017 — datetime.UTC missing in this runtime
                duration = (now - started_at).total_seconds() if started_at else None
                delivery = compute_delivery_metrics(text, duration)
                try:
                    answer, next_question, session_complete = await process_text_answer(
                        db, session, sq, text, mode, delivery=delivery
                    )
                    await db.commit()
                except (ClaudeAPIError, ClaudeParseError) as exc:
                    await db.rollback()
                    logger.error("Voice scoring failed for session=%s: %s", session_id, exc)
                    # Rollback expires ORM state; reload before continuing the loop.
                    session = (await db.execute(select(Session).where(Session.id == session_id))).scalar_one_or_none()
                    if session is None:
                        await websocket.close(code=4404, reason="Session not found")
                        return
                    await websocket.send_json({"type": "error", "detail": "AI scoring failed. Please try again."})
                    continue

                await websocket.send_json(
                    {
                        "type": "result",
                        "answer_id": str(answer.id),
                        "total_score": answer.total_score,
                        "feedback_text": answer.feedback_text,
                        "wpm": delivery["wpm"],
                        "filler_count": delivery["filler_count"],
                        "session_complete": session_complete,
                        "next_question": next_question.model_dump(mode="json") if next_question else None,
                    }
                )
                if session_complete:
                    await websocket.close(code=1000, reason="Session complete")
                    return
    except WebSocketDisconnect:
        return
