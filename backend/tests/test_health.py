"""
Tests for the health check endpoint.

These tests verify the endpoint returns the correct structure.
Note: In CI without Postgres/Redis running, the health check will report
"degraded" status — that's expected and still a valid test.
"""

import pytest

from app.config import settings


@pytest.mark.asyncio
async def test_health_endpoint_returns_200(client):
    """Health endpoint should always return 200, even if dependencies are down."""
    response = await client.get("/api/v1/health")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_health_endpoint_has_required_fields(client):
    """Health response must include status, version, database, and redis fields."""
    response = await client.get("/api/v1/health")
    data = response.json()

    assert "status" in data
    assert "version" in data
    assert "database" in data
    assert "redis" in data


@pytest.mark.asyncio
async def test_health_endpoint_returns_version(client):
    """Health response should include the current app version."""
    response = await client.get("/api/v1/health")
    data = response.json()

    assert data["version"] == settings.APP_VERSION
