"""
Health check endpoint.

This isn't just "return 200 OK" — it actually pings Postgres and Redis to verify
they're reachable. Docker healthchecks, load balancers, and CI pipelines use this
to know if the backend is truly ready to serve requests.
"""

import logging

import redis.asyncio as aioredis
from fastapi import APIRouter
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.schemas.health import HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check service health",
    description="Verifies that the backend, database, and cache are all operational.",
)
async def health_check() -> HealthResponse:
    """
    Check connectivity to Postgres and Redis.

    Returns a JSON object with the status of each dependency.
    Any failure returns the specific component that's down.
    """
    db_status = await _check_database()
    redis_status = await _check_redis()

    overall = "healthy" if db_status == "connected" and redis_status == "connected" else "degraded"

    return HealthResponse(
        status=overall,
        version=settings.APP_VERSION,
        database=db_status,
        redis=redis_status,
    )


async def _check_database() -> str:
    """Ping Postgres with a simple SELECT 1 query."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "connected"
    except Exception as e:
        logger.error("Database health check failed: %s", e)
        return f"error: {type(e).__name__}"


async def _check_redis() -> str:
    """Ping Redis to verify it's reachable."""
    try:
        client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
        await client.ping()
        await client.aclose()
        return "connected"
    except Exception as e:
        logger.error("Redis health check failed: %s", e)
        return f"error: {type(e).__name__}"
