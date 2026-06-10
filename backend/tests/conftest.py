"""
Pytest fixtures for the InterviewIQ backend.

conftest.py is a special pytest file — fixtures defined here are automatically
available to all test files in this directory (no imports needed).

The `client` fixture creates an async HTTP test client that talks to the FastAPI
app directly in-memory — no actual server is started, no ports are used.
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.fixture(scope="session")
async def client():
    """
    Async HTTP test client for the FastAPI app.

    Uses httpx's ASGITransport to call the app directly (in-process),
    so tests run fast and don't need a running server.
    Scoped to session so all tests share one event loop and one DB connection pool.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
