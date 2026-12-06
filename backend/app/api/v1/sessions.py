"""
Interview session endpoints.

POST /api/v1/sessions                    — create a new session
POST /api/v1/sessions/{id}/start         — generate questions + start session
GET  /api/v1/sessions/{id}               — get session status
POST /api/v1/sessions/{id}/answers       — submit an answer, receive score + next question
POST /api/v1/sessions/{id}/complete      — finalize session, generate executive summary
GET  /api/v1/sessions/{id}/summary       — retrieve full session results
"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.answer import Answer
from app.models.job_description import JobDescription
from app.models.question import Question
from app.models.session import Session
from app.models.session_question import SessionQuestion
from app.models.skill_gap import SkillGap
from app.models.user import User
from app.schemas.answer import AnswerResponse, AnswerSubmit
from app.schemas.question import AnswerInSummary, QuestionInSession, QuestionWithAnswer
from app.schemas.session import (
    SessionCreate,
    SessionResponse,
    SessionStartResponse,
    SessionSummaryResponse,
)
from app.services import interview_service
from app.services.claude_service import ClaudeAPIError, ClaudeParseError
from app.services.ladder_service import allowed_modes

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/sessions", tags=["sessions"])

_N_QUESTIONS = 5


# =============================================================================
# ENDPOINTS
# =============================================================================


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    body: SessionCreate,
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    """
    Create a new interview session.

    Sets status='setup'. Call POST /sessions/{id}/start to begin.
    """
    # Validate user
    await _get_user_or_404(body.user_id, db)

    # Optionally validate JD
    if body.jd_id is not None:
        jd_result = await db.execute(select(JobDescription).where(JobDescription.id == body.jd_id))
        if not jd_result.scalar_one_or_none():
            raise HTTPException(status_code=404, detail="Job description not found")

    session = Session(
        user_id=body.user_id,
        job_description_id=body.jd_id,
        interview_type="behavioral",
        persona=body.persona,
        confidence_level=body.confidence_level,
        status="setup",
    )
    db.add(session)
    await db.flush()
    return SessionResponse.model_validate(session)


@router.post("/{session_id}/start", response_model=SessionStartResponse)
async def start_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> SessionStartResponse:
    """
    Start a session: generate 5 behavioral questions via Claude and transition to active.

    Questions are tailored to the linked JD and gap analysis (if jd_id was set).
    Returns the first question immediately.
    """
    session = await _get_session_or_404(session_id, db)

    if session.status != "setup":
        raise HTTPException(
            status_code=409,
            detail=f"Session is already '{session.status}'. Only 'setup' sessions can be started.",
        )

    # Load JD data + skill gaps for question personalisation (optional)
    jd_data: dict = {}
    skill_gaps: list = []
    if session.job_description_id:
        jd_result = await db.execute(select(JobDescription).where(JobDescription.id == session.job_description_id))
        jd = jd_result.scalar_one_or_none()
        if jd:
            jd_data = {
                "company_name": jd.company_name,
                "role_title": jd.role_title,
                "seniority_level": jd.seniority_level,
                "required_skills": jd.required_skills,
                "tech_stack": jd.tech_stack,
            }
            gaps_result = await db.execute(
                select(SkillGap).where(
                    SkillGap.job_description_id == session.job_description_id,
                    SkillGap.user_id == session.user_id,
                )
            )
            skill_gaps = [
                {
                    "skill_name": g.skill_name,
                    "match_type": g.match_type,
                    "bridge_suggestion": g.bridge_suggestion,
                }
                for g in gaps_result.scalars().all()
            ]

    # Generate questions via Claude
    try:
        questions_data = await interview_service.generate_behavioral_questions(
            jd_data=jd_data,
            skill_gaps=skill_gaps,
            persona=session.persona,
            n=_N_QUESTIONS,
        )
    except (ClaudeAPIError, ClaudeParseError) as exc:
        logger.error("Question generation failed for session=%s: %s", session_id, exc)
        raise HTTPException(
            status_code=502,
            detail="AI question generation failed. Please try again.",
        ) from exc

    # Persist Question rows + SessionQuestion rows.
    # Store (sq, question) pairs to avoid async lazy-loading issues later.
    sq_question_pairs: list[tuple[SessionQuestion, Question]] = []
    for i, q_data in enumerate(questions_data[:_N_QUESTIONS], start=1):
        question = Question(
            category=q_data.get("category", "behavioral_universal"),
            subcategory=q_data.get("subcategory"),
            difficulty=int(q_data.get("difficulty", 3)),
            question_text=q_data["question_text"],
            source="generated",
            company_tag=jd_data.get("company_name"),
            expected_format=q_data.get("expected_format", "STAR"),
            sample_answer=q_data.get("sample_answer"),
        )
        db.add(question)
        await db.flush()  # get question.id before creating SessionQuestion

        sq = SessionQuestion(
            session_id=session_id,
            question_id=question.id,
            position=i,
            asked_at=datetime.now(timezone.utc) if i == 1 else None,
        )
        db.add(sq)
        sq_question_pairs.append((sq, question))

    await db.flush()

    # Update session status
    session.status = "active"
    session.started_at = datetime.now(timezone.utc)
    session.total_questions = _N_QUESTIONS
    await db.flush()

    first_sq, first_q = sq_question_pairs[0]
    first_question = QuestionInSession(
        session_question_id=first_sq.id,
        position=first_sq.position,
        question_text=first_q.question_text,
        expected_format=first_q.expected_format,
    )

    return SessionStartResponse(
        session_id=session_id,
        status="active",
        first_question=first_question,
    )


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> SessionResponse:
    """Get current session status and metadata."""
    session = await _get_session_or_404(session_id, db)
    return SessionResponse.model_validate(session)


async def process_text_answer(
    db: AsyncSession,
    session: Session,
    sq: SessionQuestion,
    answer_text: str,
    answer_mode: str,
    delivery: dict | None = None,
) -> tuple[Answer, QuestionInSession | None, bool]:
    """Score and store one answer, then locate the next unanswered question.

    Shared by the typed HTTP endpoint and the voice WebSocket handler so a
    spoken transcript gets exactly the same scoring as typed text.
    Claude errors propagate for the caller to map onto its transport.
    Delivery metrics (wpm/fillers) ride along when the caller measured them.
    """
    # Guard: no existing answer for this session_question
    existing_answer_result = await db.execute(select(Answer).where(Answer.session_question_id == sq.id))
    if existing_answer_result.scalar_one_or_none():
        raise HTTPException(
            status_code=409,
            detail="This question has already been answered.",
        )

    # Load question text for scoring
    q_result = await db.execute(select(Question).where(Question.id == sq.question_id))
    question = q_result.scalar_one_or_none()
    if not question:
        raise HTTPException(status_code=404, detail="Question record not found.")

    # Score the answer via Claude
    score_data = await interview_service.score_behavioral_answer(
        question_text=question.question_text,
        answer_text=answer_text,
        persona=session.persona,
    )

    # Persist answer
    metrics = delivery or {}
    answer = Answer(
        session_question_id=sq.id,
        user_id=session.user_id,
        answer_text=answer_text,
        answer_mode=answer_mode,
        wpm=metrics.get("wpm"),
        filler_count=metrics.get("filler_count"),
        filler_counts=metrics.get("fillers"),
        score_ambiguity=score_data.get("score_ambiguity"),
        score_scope_influence=score_data.get("score_scope_influence"),
        score_execution=score_data.get("score_execution"),
        score_communication=score_data.get("score_communication"),
        score_impact=score_data.get("score_impact"),
        total_score=score_data.get("total_score"),
        star_detected=score_data.get("star_detected", False),
        star_quality=score_data.get("star_quality"),
        feedback_text=score_data.get("feedback_text"),
        improvement_suggestion=score_data.get("improvement_suggestion"),
        rewrite_example=score_data.get("rewrite_example"),
    )
    db.add(answer)
    await db.flush()

    # Find next unanswered question
    all_sq_result = await db.execute(
        select(SessionQuestion).where(SessionQuestion.session_id == session.id).order_by(SessionQuestion.position)
    )
    all_sqs = all_sq_result.scalars().all()

    answered_sq_ids_result = await db.execute(
        select(Answer.session_question_id).where(Answer.session_question_id.in_([s.id for s in all_sqs]))
    )
    answered_ids = {row for row in answered_sq_ids_result.scalars().all()}

    next_sq = next((s for s in all_sqs if s.id not in answered_ids), None)

    next_question: QuestionInSession | None = None
    session_complete = False

    if next_sq:
        # Load next question text
        next_q_result = await db.execute(select(Question).where(Question.id == next_sq.question_id))
        next_question_obj = next_q_result.scalar_one_or_none()
        if next_question_obj:
            # Mark it as asked
            next_sq.asked_at = datetime.now(timezone.utc)
            next_question = QuestionInSession(
                session_question_id=next_sq.id,
                position=next_sq.position,
                question_text=next_question_obj.question_text,
                expected_format=next_question_obj.expected_format,
            )
    else:
        session_complete = True

    return answer, next_question, session_complete


@router.post("/{session_id}/answers", response_model=AnswerResponse)
async def submit_answer(
    session_id: uuid.UUID,
    body: AnswerSubmit,
    db: AsyncSession = Depends(get_db),
) -> AnswerResponse:
    """
    Submit an answer to the current question.

    Claude scores the answer across 5 behavioral dimensions, detects STAR structure,
    and generates personalized feedback. Returns the next question or signals completion.
    """
    session = await _get_session_or_404(session_id, db)

    if session.status != "active":
        raise HTTPException(
            status_code=422,
            detail=f"Session is '{session.status}'. Only active sessions accept answers.",
        )

    # Ladder gate: voice/video answers unlock by rung; stepping back to text is always allowed.
    user_result = await db.execute(select(User).where(User.id == session.user_id))
    rung_user = user_result.scalar_one_or_none()
    rung = rung_user.current_rung if rung_user else "typing"
    if body.answer_mode not in allowed_modes(rung):
        needed = "voice" if body.answer_mode == "voice" else "camera"
        raise HTTPException(
            status_code=422,
            detail=f"'{body.answer_mode}' answers unlock on the {needed} rung (currently {rung}).",
        )

    # Validate session_question belongs to this session
    sq_result = await db.execute(
        select(SessionQuestion).where(
            SessionQuestion.id == body.session_question_id,
            SessionQuestion.session_id == session_id,
        )
    )
    sq = sq_result.scalar_one_or_none()
    if not sq:
        raise HTTPException(
            status_code=404,
            detail="Question not found in this session.",
        )

    # Guard: no existing answer for this session_question
    try:
        answer, next_question, session_complete = await process_text_answer(
            db, session, sq, body.answer_text, body.answer_mode
        )
    except (ClaudeAPIError, ClaudeParseError) as exc:
        logger.error("Answer scoring failed for session=%s sq=%s: %s", session_id, sq.id, exc)
        raise HTTPException(
            status_code=502,
            detail="AI answer scoring failed. Please try again.",
        ) from exc

    return AnswerResponse(
        answer_id=answer.id,
        session_question_id=sq.id,
        position=sq.position,
        score_ambiguity=answer.score_ambiguity,
        score_scope_influence=answer.score_scope_influence,
        score_execution=answer.score_execution,
        score_communication=answer.score_communication,
        score_impact=answer.score_impact,
        total_score=answer.total_score,
        star_detected=answer.star_detected,
        star_quality=answer.star_quality,
        feedback_text=answer.feedback_text,
        improvement_suggestion=answer.improvement_suggestion,
        rewrite_example=answer.rewrite_example,
        wpm=answer.wpm,
        filler_count=answer.filler_count,
        filler_counts=answer.filler_counts,
        next_question=next_question,
        session_complete=session_complete,
    )


@router.post("/{session_id}/complete", response_model=SessionSummaryResponse)
async def complete_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> SessionSummaryResponse:
    """
    Finalize a session: generate executive summary, update user_progress and streaks.

    All 5 questions must be answered before completing.
    """
    session = await _get_session_or_404(session_id, db)

    if session.status != "active":
        raise HTTPException(
            status_code=422,
            detail=f"Session is '{session.status}'. Only active sessions can be completed.",
        )

    # Load all session_questions + answers
    all_sq_result = await db.execute(
        select(SessionQuestion).where(SessionQuestion.session_id == session_id).order_by(SessionQuestion.position)
    )
    all_sqs = all_sq_result.scalars().all()

    # Load answers for all session_questions
    sq_ids = [sq.id for sq in all_sqs]
    answers_result = await db.execute(select(Answer).where(Answer.session_question_id.in_(sq_ids)))
    answers_by_sq: dict[uuid.UUID, Answer] = {a.session_question_id: a for a in answers_result.scalars().all()}

    unanswered = [sq for sq in all_sqs if sq.id not in answers_by_sq]
    if unanswered:
        raise HTTPException(
            status_code=422,
            detail=f"{len(unanswered)} question(s) not yet answered. Answer all questions first.",
        )

    # Build Q&A list for summary prompt
    questions_with_answers: list[dict] = []
    for sq in all_sqs:
        q_result = await db.execute(select(Question).where(Question.id == sq.question_id))
        q = q_result.scalar_one_or_none()
        a = answers_by_sq[sq.id]
        if q:
            questions_with_answers.append(
                {
                    "question_text": q.question_text,
                    "answer_text": a.answer_text,
                    "scores": {
                        "ambiguity": a.score_ambiguity,
                        "scope_influence": a.score_scope_influence,
                        "execution": a.score_execution,
                        "communication": a.score_communication,
                        "impact": a.score_impact,
                        "total_score": a.total_score,
                    },
                    "feedback_text": a.feedback_text,
                }
            )

    # Compute overall_score
    scores = [a.total_score for a in answers_by_sq.values() if a.total_score is not None]
    overall_score = round(sum(scores) / len(scores), 1) if scores else None

    # Generate executive summary via Claude
    try:
        summary_data = await interview_service.generate_session_summary(
            persona=session.persona,
            questions_with_answers=questions_with_answers,
        )
    except (ClaudeAPIError, ClaudeParseError) as exc:
        logger.error("Session summary failed for session=%s: %s", session_id, exc)
        raise HTTPException(
            status_code=502,
            detail="AI summary generation failed. Please try again.",
        ) from exc

    # Compute duration
    now = datetime.now(timezone.utc)
    duration = None
    if session.started_at:
        started = session.started_at
        if started.tzinfo is None:
            from datetime import timezone as tz

            started = started.replace(tzinfo=tz.utc)
        duration = int((now - started).total_seconds())

    # Update session
    executive_summary = {
        "strengths": summary_data.get("strengths", []),
        "improvements": summary_data.get("improvements", []),
        "predicted_readiness_msg": summary_data.get("predicted_readiness_msg", ""),
    }
    session.status = "completed"
    session.completed_at = now
    session.overall_score = overall_score
    session.executive_summary = executive_summary
    session.duration_seconds = duration
    await db.flush()

    # Upsert user_progress for (user_id, 'behavioral')
    await _upsert_user_progress(session.user_id, overall_score, db)

    # Upsert streaks
    await _upsert_streak(session.user_id, db)

    return await _build_summary_response(session, all_sqs, answers_by_sq, db)


@router.get("/{session_id}/summary", response_model=SessionSummaryResponse)
async def get_session_summary(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> SessionSummaryResponse:
    """
    Retrieve the full results of a completed session.

    Returns 422 if the session has not been completed yet.
    """
    session = await _get_session_or_404(session_id, db)

    if session.status != "completed":
        raise HTTPException(
            status_code=422,
            detail=f"Session is '{session.status}'. Summary is only available after completion.",
        )

    all_sq_result = await db.execute(
        select(SessionQuestion).where(SessionQuestion.session_id == session_id).order_by(SessionQuestion.position)
    )
    all_sqs = all_sq_result.scalars().all()

    sq_ids = [sq.id for sq in all_sqs]
    answers_result = await db.execute(select(Answer).where(Answer.session_question_id.in_(sq_ids)))
    answers_by_sq: dict[uuid.UUID, Answer] = {a.session_question_id: a for a in answers_result.scalars().all()}

    return await _build_summary_response(session, all_sqs, answers_by_sq, db)


# =============================================================================
# HELPERS
# =============================================================================


async def _get_session_or_404(session_id: uuid.UUID, db: AsyncSession) -> Session:
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


async def _get_user_or_404(user_id: uuid.UUID, db: AsyncSession) -> User:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def _build_summary_response(
    session: Session,
    all_sqs: list[SessionQuestion],
    answers_by_sq: dict[uuid.UUID, Answer],
    db: AsyncSession,
) -> SessionSummaryResponse:
    """Hydrate all session_questions with their questions and answers."""
    questions_with_answers: list[QuestionWithAnswer] = []
    for sq in all_sqs:
        q_result = await db.execute(select(Question).where(Question.id == sq.question_id))
        q = q_result.scalar_one_or_none()
        answer = answers_by_sq.get(sq.id)

        answer_schema = None
        if answer:
            answer_schema = AnswerInSummary(
                id=answer.id,
                answer_text=answer.answer_text,
                score_ambiguity=answer.score_ambiguity,
                score_scope_influence=answer.score_scope_influence,
                score_execution=answer.score_execution,
                score_communication=answer.score_communication,
                score_impact=answer.score_impact,
                total_score=answer.total_score,
                star_detected=answer.star_detected,
                star_quality=answer.star_quality,
                feedback_text=answer.feedback_text,
                improvement_suggestion=answer.improvement_suggestion,
                rewrite_example=answer.rewrite_example,
            )

        questions_with_answers.append(
            QuestionWithAnswer(
                session_question_id=sq.id,
                position=sq.position,
                question_text=q.question_text if q else "[deleted]",
                expected_format=q.expected_format if q else None,
                answer=answer_schema,
            )
        )

    return SessionSummaryResponse(
        session_id=session.id,
        user_id=session.user_id,
        interview_type=session.interview_type,
        persona=session.persona,
        overall_score=session.overall_score,
        duration_seconds=session.duration_seconds,
        executive_summary=session.executive_summary,
        questions=questions_with_answers,
    )


async def _upsert_user_progress(
    user_id: uuid.UUID,
    overall_score: float | None,
    db: AsyncSession,
) -> None:
    """
    Upsert user_progress row for (user_id, 'behavioral').
    Increments session count and recalculates avg/highest score.
    """
    await db.execute(
        text("""
            INSERT INTO user_progress (id, user_id, interview_type, sessions_completed,
                avg_readiness_score, highest_score, last_session_at, updated_at)
            VALUES (gen_random_uuid(), :user_id, 'behavioral', 1,
                COALESCE(:score, 0), COALESCE(:score, 0), NOW(), NOW())
            ON CONFLICT (user_id, interview_type) DO UPDATE SET
                sessions_completed = user_progress.sessions_completed + 1,
                avg_readiness_score = (
                    user_progress.avg_readiness_score * user_progress.sessions_completed
                    + COALESCE(:score, 0)
                ) / (user_progress.sessions_completed + 1),
                highest_score = GREATEST(user_progress.highest_score, COALESCE(:score, 0)),
                last_session_at = NOW(),
                updated_at = NOW()
        """),
        {"user_id": str(user_id), "score": overall_score},
    )


async def _upsert_streak(user_id: uuid.UUID, db: AsyncSession) -> None:
    """
    Upsert streaks row for the user.
    Increments streak if practiced today or yesterday; resets if gap > 1 day.
    """
    await db.execute(
        text("""
            INSERT INTO streaks (id, user_id, current_streak, longest_streak,
                last_practice_date, updated_at)
            VALUES (gen_random_uuid(), :user_id, 1, 1, CURRENT_DATE, NOW())
            ON CONFLICT (user_id) DO UPDATE SET
                current_streak = CASE
                    WHEN streaks.last_practice_date = CURRENT_DATE THEN streaks.current_streak
                    WHEN streaks.last_practice_date = CURRENT_DATE - INTERVAL '1 day'
                        THEN streaks.current_streak + 1
                    ELSE 1
                END,
                longest_streak = GREATEST(
                    streaks.longest_streak,
                    CASE
                        WHEN streaks.last_practice_date = CURRENT_DATE THEN streaks.current_streak
                        WHEN streaks.last_practice_date = CURRENT_DATE - INTERVAL '1 day'
                            THEN streaks.current_streak + 1
                        ELSE 1
                    END
                ),
                last_practice_date = CURRENT_DATE,
                updated_at = NOW()
        """),
        {"user_id": str(user_id)},
    )
