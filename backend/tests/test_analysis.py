"""
Tests for gap analysis endpoints.

The happy-path test creates a real user + JD in the DB, mocks Claude,
and verifies the full prep profile shape.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

# ---------------------------------------------------------------------------
# GET /api/v1/jd/{jd_id}/gaps  (before analyze has been run)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_gaps_no_analysis_returns_404(client):
    """Fetching gaps before running analyze returns 404."""
    response = await client.get(
        f"/api/v1/jd/{uuid.uuid4()}/gaps",
        params={"user_id": str(uuid.uuid4())},
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# POST /api/v1/jd/{jd_id}/analyze
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analyze_jd_not_found_returns_404(client):
    """Analyzing a nonexistent JD returns 404."""
    response = await client.post(
        f"/api/v1/jd/{uuid.uuid4()}/analyze",
        params={"user_id": str(uuid.uuid4())},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_analyze_user_not_found_returns_404(client):
    """Analyzing with a nonexistent user_id returns 404 (after a valid JD is created)."""
    # Create user + JD
    user = await client.post(
        "/api/v1/users",
        json={"email": f"analyzejd_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Analyze JD"},
    )
    user_id = user.json()["id"]

    with patch("app.services.claude_service.parse_job_description", new_callable=AsyncMock) as mock_jd:
        mock_jd.return_value = {
            "company_name": None,
            "role_title": "DE",
            "seniority_level": "mid",
            "required_skills": ["Python", "SQL"],
            "tech_stack": ["Python"],
            "interview_focus_weights": {"behavioral": 1.0},
        }
        jd_resp = await client.post(
            "/api/v1/jd",
            json={
                "user_id": user_id,
                "raw_text": "Data Engineer role requiring Python and SQL proficiency in a fast-paced environment.",
            },
        )
    jd_id = jd_resp.json()["id"]

    # Use a nonexistent user_id
    response = await client.post(
        f"/api/v1/jd/{jd_id}/analyze",
        params={"user_id": str(uuid.uuid4())},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_analyze_no_resume_returns_422(client):
    """Analyzing for a user who has no resume yet returns 422."""
    user = await client.post(
        "/api/v1/users",
        json={"email": f"noresume_{uuid.uuid4().hex[:8]}@example.com", "display_name": "No Resume"},
    )
    user_id = user.json()["id"]

    with patch("app.services.claude_service.parse_job_description", new_callable=AsyncMock) as mock_jd:
        mock_jd.return_value = {
            "company_name": None,
            "role_title": "DE",
            "seniority_level": "mid",
            "required_skills": ["Python"],
            "tech_stack": [],
            "interview_focus_weights": {},
        }
        jd_resp = await client.post(
            "/api/v1/jd",
            json={
                "user_id": user_id,
                "raw_text": "Data Engineer role that requires Python skills and analytical mindset to succeed.",
            },
        )
    jd_id = jd_resp.json()["id"]

    # User has no resume → 422
    response = await client.post(
        f"/api/v1/jd/{jd_id}/analyze",
        params={"user_id": user_id},
    )
    assert response.status_code == 422
    assert "resume" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_analyze_happy_path(client):
    """
    Happy path: full gap analysis run with mocked Claude.
    Verifies GapAnalysisResult shape and readiness_pct calculation.
    """
    # Setup: user with skills + JD with required_skills
    user = await client.post(
        "/api/v1/users",
        json={"email": f"fullflow_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Full Flow"},
    )
    user_id = user.json()["id"]

    fake_skills = [
        {"name": "Python", "proficiency": "advanced", "years_exp": 3, "evidence": "Python at Corp"},
        {"name": "SQL", "proficiency": "intermediate", "years_exp": 2, "evidence": "SQL daily"},
    ]
    required_skills = ["Python", "SQL", "Spark"]

    # Upload resume (mocked)
    with (
        patch("app.services.s3_service.upload_file", new_callable=AsyncMock) as mock_s3,
        patch("app.services.pdf_service.extract_text_from_pdf", new_callable=AsyncMock) as mock_pdf,
        patch("app.services.claude_service.extract_resume_skills", new_callable=AsyncMock) as mock_resume,
    ):
        mock_s3.return_value = f"resumes/{user_id}/test.pdf"
        mock_pdf.return_value = "John resume text..."
        mock_resume.return_value = {"extracted_skills": fake_skills, "experience_years": 3}
        await client.post(
            f"/api/v1/users/{user_id}/resume",
            files={"file": ("resume.pdf", b"%PDF-1.4 fake", "application/pdf")},
        )

    # Create JD (mocked)
    with patch("app.services.claude_service.parse_job_description", new_callable=AsyncMock) as mock_jd:
        mock_jd.return_value = {
            "company_name": "TestCo",
            "role_title": "Data Engineer",
            "seniority_level": "mid",
            "required_skills": required_skills,
            "tech_stack": ["Python", "Spark"],
            "interview_focus_weights": {"behavioral": 0.5, "python_dsa": 0.5},
        }
        jd_resp = await client.post(
            "/api/v1/jd",
            json={
                "user_id": user_id,
                "raw_text": "Data Engineer at TestCo — Python, SQL, and Spark required for big data pipeline work.",
            },
        )
    jd_id = jd_resp.json()["id"]

    # Run gap analysis (mocked Claude)
    gap_response = [
        {
            "skill_name": "Python",
            "match_type": "strong",
            "confidence_score": 0.95,
            "bridge_suggestion": None,
            "evidence": "Python at Corp",
        },
        {
            "skill_name": "SQL",
            "match_type": "partial",
            "confidence_score": 0.70,
            "bridge_suggestion": "Highlight analytical SQL experience.",
            "evidence": "SQL daily",
        },
        {
            "skill_name": "Spark",
            "match_type": "gap",
            "confidence_score": 0.90,
            "bridge_suggestion": "Take Spark fundamentals course.",
            "evidence": None,
        },
    ]

    with patch("app.services.claude_service.analyze_skill_gaps", new_callable=AsyncMock) as mock_gaps:
        mock_gaps.return_value = gap_response
        response = await client.post(
            f"/api/v1/jd/{jd_id}/analyze",
            params={"user_id": user_id},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["total_skills_analyzed"] == 3
    assert data["strong_count"] == 1
    assert data["partial_count"] == 1
    assert data["gap_count"] == 1
    assert data["readiness_pct"] == pytest.approx(66.7, abs=0.1)
    assert len(data["gaps"]) == 3

    # Verify GET /gaps also returns the same data
    get_resp = await client.get(
        f"/api/v1/jd/{jd_id}/gaps",
        params={"user_id": user_id},
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["total_skills_analyzed"] == 3
