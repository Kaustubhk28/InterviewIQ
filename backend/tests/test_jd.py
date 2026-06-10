"""
Tests for job description endpoints.

Most tests mock the Claude service so they don't require an Anthropic API key.
"""

import uuid
from unittest.mock import AsyncMock, patch

import pytest


# ---------------------------------------------------------------------------
# POST /api/v1/jd
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_jd_user_not_found_returns_404(client):
    """Creating a JD for a nonexistent user returns 404."""
    response = await client.post(
        "/api/v1/jd",
        json={
            "user_id": str(uuid.uuid4()),
            "raw_text": "x" * 60,
        },
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_create_jd_text_too_short_returns_422(client):
    """JD text shorter than 50 chars is rejected by Pydantic validation."""
    response = await client.post(
        "/api/v1/jd",
        json={
            "user_id": str(uuid.uuid4()),
            "raw_text": "too short",
        },
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_create_jd_happy_path(client):
    """Happy path: JD is created and Claude-parsed fields are returned."""
    # Create a user first
    user = await client.post(
        "/api/v1/users",
        json={"email": f"jdtest_{uuid.uuid4().hex[:8]}@example.com", "display_name": "JD Tester"},
    )
    assert user.status_code == 201
    user_id = user.json()["id"]

    parsed_response = {
        "company_name": "Acme Corp",
        "role_title": "Data Engineer",
        "seniority_level": "mid",
        "required_skills": ["Python", "SQL", "Spark", "AWS"],
        "tech_stack": ["Python", "Apache Spark", "AWS S3", "dbt"],
        "interview_focus_weights": {"behavioral": 0.4, "sql": 0.3, "python_dsa": 0.3},
    }

    with patch("app.services.claude_service.parse_job_description", new_callable=AsyncMock) as mock_claude:
        mock_claude.return_value = parsed_response

        response = await client.post(
            "/api/v1/jd",
            json={
                "user_id": user_id,
                "raw_text": "We are looking for a mid-level Data Engineer with Python, SQL, and Spark expertise to join our data platform team at Acme Corp.",
            },
        )

    assert response.status_code == 201
    data = response.json()
    assert data["company_name"] == "Acme Corp"
    assert data["role_title"] == "Data Engineer"
    assert data["seniority_level"] == "mid"
    assert "Python" in data["required_skills"]
    assert data["user_id"] == user_id


# ---------------------------------------------------------------------------
# GET /api/v1/jd/{jd_id}
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_jd_not_found_returns_404(client):
    """GET /jd/{nonexistent_id} returns 404."""
    response = await client.get(f"/api/v1/jd/{uuid.uuid4()}")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_jd_returns_200(client):
    """GET /jd/{id} returns 200 for an existing JD."""
    # Create user + JD
    user = await client.post(
        "/api/v1/users",
        json={"email": f"getjd_{uuid.uuid4().hex[:8]}@example.com", "display_name": "Get JD"},
    )
    user_id = user.json()["id"]

    with patch("app.services.claude_service.parse_job_description", new_callable=AsyncMock) as mock_claude:
        mock_claude.return_value = {
            "company_name": None,
            "role_title": "Engineer",
            "seniority_level": "senior",
            "required_skills": ["Python"],
            "tech_stack": ["Python"],
            "interview_focus_weights": {"behavioral": 1.0},
        }
        create_resp = await client.post(
            "/api/v1/jd",
            json={
                "user_id": user_id,
                "raw_text": "Senior engineer role requiring Python expertise and strong problem-solving skills in data engineering",
            },
        )

    jd_id = create_resp.json()["id"]
    response = await client.get(f"/api/v1/jd/{jd_id}")
    assert response.status_code == 200
    assert response.json()["id"] == jd_id
