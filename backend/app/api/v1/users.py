"""
User endpoints.

POST /api/v1/users                    — create a user (name + email, no auth in Phase 1)
GET  /api/v1/users/{user_id}          — get user profile with skills
POST /api/v1/users/{user_id}/resume   — upload PDF resume → S3, extract text, extract skills via Claude
"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.user import User
from app.schemas.user import ResumeUploadResponse, UserCreate, UserResponse
from app.services import claude_service, pdf_service, s3_service
from app.services.claude_service import ClaudeAPIError, ClaudeParseError
from app.services.pdf_service import PDFExtractionError
from app.services.s3_service import S3UploadError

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
        raise HTTPException(status_code=502, detail="Failed to store resume. Please try again.")

    # --- Extract text ---
    try:
        resume_text = await pdf_service.extract_text_from_pdf(pdf_bytes)
    except PDFExtractionError as exc:
        raise HTTPException(status_code=422, detail=f"Could not parse PDF: {exc}")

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
        raise HTTPException(status_code=502, detail="AI skill extraction failed. Please try again.")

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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _get_user_or_404(user_id: uuid.UUID, db: AsyncSession) -> User:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user
