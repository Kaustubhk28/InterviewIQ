"""
User endpoints.

POST /api/v1/users                    — create a user (name + email, no auth in Phase 1)
GET  /api/v1/users/{user_id}          — get user profile with skills
POST /api/v1/users/{user_id}/resume   — upload PDF resume → S3, extract text, extract skills via Claude
GET  /api/v1/users/{user_id}/weak-spots    — weakest stories and competencies over full history
GET  /api/v1/users/{user_id}/tonights-set  — adaptive practice set with a reason per pick
POST /api/v1/users/{user_id}/daily-practice — five-minute session: top story plus one question
GET  /api/v1/users/{user_id}/nudge          — evening nudge naming tonight's story
GET  /api/v1/users/{user_id}/ladder         — ladder state with criteria shown openly
POST /api/v1/users/{user_id}/ladder         — step up (earned) or down (always allowed)
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.job_description import JobDescription
from app.models.question import Question
from app.models.session import Session
from app.models.session_question import SessionQuestion
from app.models.skill_gap import SkillGap
from app.models.story import Story
from app.models.user import User
from app.schemas.question import QuestionInSession
from app.schemas.story import (
    DailyPracticeResponse,
    NudgeResponse,
    TonightPick,
    TonightSetResponse,
    WeakSpotsResponse,
)
from app.schemas.user import (
    LadderStateResponse,
    LadderUpdate,
    ResumeUploadResponse,
    UserCreate,
    UserResponse,
)
from app.services import claude_service, interview_service, pdf_service, s3_service
from app.services.claude_service import ClaudeAPIError, ClaudeParseError
from app.services.ladder_service import LadderError, advance_ladder, allowed_modes, ladder_criteria
from app.services.pdf_service import PDFExtractionError
from app.services.s3_service import S3UploadError
from app.services.story_service import (
    StoryBankError,
    build_nudge,
    build_tonights_set,
    get_weak_spots,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/users", tags=["users"])

_MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, db: AsyncSession = Depends(get_db)) -> UserResponse:
    """
    Create a new user.

    Email must be unique — returns 409 if already registered.
    No authentication in Phase 1; password_hash is stored as an empty string.
    """
    result = await db.execute(select(User).where(User.email == body.email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        email=body.email,
        display_name=body.display_name,
        password_hash="",  # Auth is a later phase
    )
    db.add(user)
    await db.flush()
    return UserResponse.model_validate(user)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(user_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> UserResponse:
    """Get a user profile by ID."""
    user = await _get_user_or_404(user_id, db)
    return UserResponse.model_validate(user)


@router.post("/{user_id}/resume", response_model=ResumeUploadResponse)
async def upload_resume(
    user_id: uuid.UUID,
    file: UploadFile = File(..., description="PDF resume (max 10 MB)"),
    db: AsyncSession = Depends(get_db),
) -> ResumeUploadResponse:
    """
    Upload a resume PDF for a user.

    Pipeline:
      1. Validate file type and size.
      2. Upload to S3 at resumes/{user_id}/{timestamp}.pdf
      3. Extract plain text with pypdf.
      4. Call Claude to extract structured skills from the text.
      5. Persist resume_s3_key, resume_text, skills, experience_years on the user.

    Returns the extracted skills and a summary message.
    """
    user = await _get_user_or_404(user_id, db)

    # --- Validate content type ---
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(
            status_code=422,
            detail=f"Only PDF files are accepted. Got: {file.content_type}",
        )

    pdf_bytes = await file.read()

    if len(pdf_bytes) == 0:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")

    if len(pdf_bytes) > _MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit")

    # --- Upload to S3 ---
    timestamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d%H%M%S")
    s3_key = f"resumes/{user_id}/{timestamp}.pdf"
    try:
        await s3_service.upload_file(pdf_bytes, s3_key)
    except S3UploadError as exc:
        logger.error("Resume S3 upload failed for user %s: %s", user_id, exc)
        raise HTTPException(status_code=502, detail="Failed to store resume. Please try again.") from exc

    # --- Extract text ---
    try:
        resume_text = await pdf_service.extract_text_from_pdf(pdf_bytes)
    except PDFExtractionError as exc:
        raise HTTPException(status_code=422, detail=f"Could not parse PDF: {exc}") from exc

    if not resume_text.strip():
        raise HTTPException(
            status_code=422,
            detail="PDF appears to be image-only — no text could be extracted. Please use a text-based PDF.",
        )

    # --- Claude skill extraction ---
    try:
        parse_result = await claude_service.extract_resume_skills(resume_text)
    except (ClaudeAPIError, ClaudeParseError) as exc:
        logger.error("Claude resume parsing failed for user %s: %s", user_id, exc)
        raise HTTPException(status_code=502, detail="AI skill extraction failed. Please try again.") from exc

    # --- Persist on user ---
    user.resume_s3_key = s3_key
    user.resume_text = resume_text
    user.skills = parse_result["extracted_skills"]
    user.experience_years = parse_result.get("experience_years")

    skill_count = len(parse_result["extracted_skills"])
    return ResumeUploadResponse(
        user_id=user_id,
        resume_s3_key=s3_key,
        skills_extracted=parse_result["extracted_skills"],
        experience_years=parse_result.get("experience_years"),
        message=f"Resume processed successfully. Extracted {skill_count} skill(s).",
    )


@router.get("/{user_id}/weak-spots", response_model=WeakSpotsResponse)
async def get_user_weak_spots(user_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> WeakSpotsResponse:
    """Weakest stories and competencies over the user's full history."""
    await _get_user_or_404(user_id, db)
    return WeakSpotsResponse.model_validate(await get_weak_spots(db, user_id))


@router.get("/{user_id}/tonights-set", response_model=TonightSetResponse)
async def get_tonights_set(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    jd_id: uuid.UUID | None = Query(default=None, description="Role to tailor gap picks to"),
    size: int = Query(default=4, ge=1, le=10, description="Number of stories in the set"),
) -> TonightSetResponse:
    """Tonight's adaptive practice set with a reason per pick."""
    await _get_user_or_404(user_id, db)
    try:
        result = await build_tonights_set(db, user_id, jd_id=jd_id, set_size=size)
    except StoryBankError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return TonightSetResponse.model_validate(result)


@router.post("/{user_id}/daily-practice", response_model=DailyPracticeResponse, status_code=status.HTTP_201_CREATED)
async def start_daily_practice(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    jd_id: uuid.UUID | None = Query(default=None, description="Role to tailor the question to"),
    persona: Literal["alex", "jordan", "morgan"] = Query(default="jordan"),
) -> DailyPracticeResponse:
    """Start a five-minute daily session: tonight's top story, one question.

    Answer via POST /sessions/{session_id}/answers (scored with feedback),
    then POST /sessions/{session_id}/complete. Record the practice via
    POST /stories/{story_id}/attempts with the session and answer ids.
    """
    await _get_user_or_404(user_id, db)
    try:
        tonight = await build_tonights_set(db, user_id, jd_id=jd_id, set_size=1)
    except StoryBankError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not tonight["picks"]:
        raise HTTPException(status_code=422, detail="No stories to practice yet.")
    pick = tonight["picks"][0]
    story = (await db.execute(select(Story).where(Story.id == pick["story_id"]))).scalar_one_or_none()
    if story is None:  # pragma: no cover — picked from the user's own stories
        raise HTTPException(status_code=404, detail="Story not found")

    jd_data: dict = {}
    skill_gaps: list = []
    if jd_id is not None:
        jd = (await db.execute(select(JobDescription).where(JobDescription.id == jd_id))).scalar_one_or_none()
        if jd is not None:
            jd_data = {
                "company_name": jd.company_name,
                "role_title": jd.role_title,
                "required_skills": jd.required_skills,
            }
            gaps = (
                (
                    await db.execute(
                        select(SkillGap).where(
                            SkillGap.job_description_id == jd_id,
                            SkillGap.user_id == user_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            skill_gaps = [
                {"skill_name": g.skill_name, "match_type": g.match_type, "bridge_suggestion": g.bridge_suggestion}
                for g in gaps
            ]

    try:
        questions = await interview_service.generate_behavioral_questions(
            jd_data=jd_data,
            skill_gaps=skill_gaps,
            persona=persona,
            n=1,
            story_context={
                "title": story.title,
                "competencies": list(story.competencies),
                "full_version": story.full_version,
            },
        )
    except (ClaudeAPIError, ClaudeParseError) as exc:
        logger.error("Daily question generation failed for user=%s: %s", user_id, exc)
        raise HTTPException(status_code=502, detail="AI question generation failed. Please try again.") from exc
    if not questions or not questions[0].get("question_text"):
        raise HTTPException(status_code=502, detail="AI question generation failed. Please try again.")
    q_data = questions[0]

    now = datetime.now(tz=timezone.utc)  # noqa: UP017 — datetime.UTC missing in this runtime
    session = Session(
        user_id=user_id,
        job_description_id=jd_id,
        interview_type="behavioral",
        persona=persona,
        confidence_level="1",
        status="active",
        started_at=now,
        total_questions=1,
    )
    db.add(session)
    await db.flush()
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
    await db.flush()
    sq = SessionQuestion(session_id=session.id, question_id=question.id, position=1, asked_at=now)
    db.add(sq)
    await db.flush()

    return DailyPracticeResponse(
        session_id=session.id,
        story=TonightPick.model_validate(pick),
        question=QuestionInSession(
            session_question_id=sq.id,
            position=sq.position,
            question_text=question.question_text,
            expected_format=question.expected_format,
        ),
    )


@router.get("/{user_id}/nudge", response_model=NudgeResponse)
async def get_nudge(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    jd_id: uuid.UUID | None = Query(default=None, description="Role to tailor the nudge to"),
) -> NudgeResponse:
    """In-app evening nudge naming tonight's story (offered from 6 PM)."""
    await _get_user_or_404(user_id, db)
    try:
        return NudgeResponse.model_validate(await build_nudge(db, user_id, jd_id=jd_id))
    except StoryBankError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{user_id}/ladder", response_model=LadderStateResponse)
async def get_ladder(user_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> LadderStateResponse:
    """Ladder state with the criteria shown openly."""
    user = await _get_user_or_404(user_id, db)
    return LadderStateResponse(
        current_rung=user.current_rung,
        rung_advanced_at=user.rung_advanced_at,
        allowed_modes=list(allowed_modes(user.current_rung)),
        criteria=ladder_criteria(user.current_rung),
    )


@router.post("/{user_id}/ladder", response_model=LadderStateResponse)
async def update_ladder(
    user_id: uuid.UUID, body: LadderUpdate, db: AsyncSession = Depends(get_db)
) -> LadderStateResponse:
    """Step up (earned) or down (always allowed) the confidence ladder."""
    user = await _get_user_or_404(user_id, db)
    try:
        await advance_ladder(db, user, body.target_rung, confirm=body.confirm)
    except LadderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return LadderStateResponse(
        current_rung=user.current_rung,
        rung_advanced_at=user.rung_advanced_at,
        allowed_modes=list(allowed_modes(user.current_rung)),
        criteria=ladder_criteria(user.current_rung),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _get_user_or_404(user_id: uuid.UUID, db: AsyncSession) -> User:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user
