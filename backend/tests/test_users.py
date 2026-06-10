"""
Tests for user endpoints.

Tests that require only the DB (create, get, duplicate check) work with the
real database when running inside Docker Compose.

Tests for the resume upload endpoint mock S3 and Claude at the service layer
so they don't need real AWS credentials or an Anthropic API key.
"""

import io
import uuid
from unittest.mock import AsyncMock, patch

import pytest


# ---------------------------------------------------------------------------
# POST /api/v1/users
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_user_returns_201(client):
    """Valid POST /users returns 201 with the created user."""
    response = await client.post(
        "/api/v1/users",
        json={"email": f"newuser_{uuid.uuid4().hex[:8]}@example.com", "display_name": "New User"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["email"].startswith("newuser_")
    assert data["display_name"] == "New User"
    assert "id" in data
    assert data["skills"] == []
    assert data["is_mentor"] is False


@pytest.mark.asyncio
async def test_create_user_duplicate_email_returns_409(client):
    """Creating two users with the same email returns 409 on the second request."""
    payload = {"email": f"dup_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Dup User"}
    r1 = await client.post("/api/v1/users", json=payload)
    assert r1.status_code == 201

    r2 = await client.post("/api/v1/users", json=payload)
    assert r2.status_code == 409
    assert "already registered" in r2.json()["detail"]


@pytest.mark.asyncio
async def test_create_user_invalid_email_returns_422(client):
    """Invalid email format is rejected by Pydantic validation."""
    response = await client.post(
        "/api/v1/users",
        json={"email": "not-an-email", "display_name": "Bad"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_user_empty_display_name_returns_422(client):
    """Empty display_name is rejected (min_length=1)."""
    response = await client.post(
        "/api/v1/users",
        json={"email": "ok@example.com", "display_name": ""},
    )
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# GET /api/v1/users/{user_id}
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_user_returns_200(client):
    """GET /users/{id} returns 200 for an existing user."""
    create = await client.post(
        "/api/v1/users",
        json={"email": f"getme_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Get Me"},
    )
    assert create.status_code == 201
    user_id = create.json()["id"]

    response = await client.get(f"/api/v1/users/{user_id}")
    assert response.status_code == 200
    assert response.json()["id"] == user_id


@pytest.mark.asyncio
async def test_get_user_not_found_returns_404(client):
    """GET /users/{nonexistent_id} returns 404."""
    fake_id = str(uuid.uuid4())
    response = await client.get(f"/api/v1/users/{fake_id}")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# POST /api/v1/users/{user_id}/resume
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resume_upload_wrong_content_type_returns_422(client):
    """Uploading a non-PDF file returns 422."""
    create = await client.post(
        "/api/v1/users",
        json={"email": f"pdftest1_{uuid.uuid4().hex[:8]}@example.com", "display_name": "PDF Test"},
    )
    user_id = create.json()["id"]

    response = await client.post(
        f"/api/v1/users/{user_id}/resume",
        files={"file": ("resume.txt", b"some text content", "text/plain")},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_resume_upload_empty_file_returns_422(client):
    """Uploading an empty file returns 422."""
    create = await client.post(
        "/api/v1/users",
        json={"email": f"pdftest2_{uuid.uuid4().hex[:8]}@example.com", "display_name": "PDF Test 2"},
    )
    user_id = create.json()["id"]

    response = await client.post(
        f"/api/v1/users/{user_id}/resume",
        files={"file": ("resume.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_resume_upload_nonexistent_user_returns_404(client):
    """Uploading a resume for a nonexistent user returns 404."""
    fake_id = str(uuid.uuid4())
    response = await client.post(
        f"/api/v1/users/{fake_id}/resume",
        files={"file": ("resume.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_resume_upload_happy_path(client):
    """
    Happy path: upload succeeds with mocked S3, PDF service, and Claude.
    Verifies the response shape and that skills are stored on the user.
    """
    create = await client.post(
        "/api/v1/users",
        json={"email": f"happyresume_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Happy"},
    )
    user_id = create.json()["id"]

    fake_skills = [
        {"name": "Python", "proficiency": "advanced", "years_exp": 3, "evidence": "Used Python at Acme Corp"},
        {"name": "SQL", "proficiency": "intermediate", "years_exp": 2, "evidence": "SQL at internship"},
    ]

    with (
        patch("app.services.s3_service.upload_file", new_callable=AsyncMock) as mock_s3,
        patch("app.services.pdf_service.extract_text_from_pdf", new_callable=AsyncMock) as mock_pdf,
        patch("app.services.claude_service.extract_resume_skills", new_callable=AsyncMock) as mock_claude,
    ):
        mock_s3.return_value = f"resumes/{user_id}/20240101.pdf"
        mock_pdf.return_value = "John Doe\nPython developer with 3 years experience..."
        mock_claude.return_value = {"extracted_skills": fake_skills, "experience_years": 3}

        response = await client.post(
            f"/api/v1/users/{user_id}/resume",
            files={"file": ("resume.pdf", b"%PDF-1.4 fake content", "application/pdf")},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["user_id"] == user_id
    assert len(data["skills_extracted"]) == 2
    assert data["experience_years"] == 3
    assert "resume_s3_key" in data

    # Verify skills were persisted
    user_resp = await client.get(f"/api/v1/users/{user_id}")
    assert len(user_resp.json()["skills"]) == 2
