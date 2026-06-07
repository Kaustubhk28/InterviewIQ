"""
FastAPI application factory for InterviewIQ.

This is the entry point. Uvicorn runs this: `uvicorn app.main:app`

Key concepts:
    - Lifespan: FastAPI's way of running code on startup/shutdown. We use it to
      verify database connectivity when the app boots. If Postgres is unreachable,
      the app logs a warning but still starts (so Docker healthchecks can report
      the degraded state instead of a crash loop).

    - CORS middleware: Allows the React frontend (running on a different port) to
      call the backend API. Without this, the browser blocks cross-origin requests.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

import app.models  # noqa: F401 — ensures all ORM models are loaded so SQLAlchemy can resolve relationships
from app.api.v1.router import v1_router
from app.config import settings
from app.database import engine

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Runs on app startup and shutdown.

    Startup: Verify Postgres is reachable (log warning if not — don't crash).
    Shutdown: Dispose the SQLAlchemy engine (close all pooled connections cleanly).
    """
    # --- Startup ---
    logger.info("Starting InterviewIQ backend v%s", settings.APP_VERSION)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        logger.info("Database connection verified")
    except Exception as e:
        logger.warning("Database not reachable on startup: %s", e)

    yield  # App runs here

    # --- Shutdown ---
    logger.info("Shutting down InterviewIQ backend")
    await engine.dispose()


def create_app() -> FastAPI:
    """
    Build and configure the FastAPI application.

    Separated into a factory function so tests can create their own app instance
    with different settings (e.g., a test database URL).
    """
    app = FastAPI(
        title="InterviewIQ",
        description="AI-powered mock interview platform",
        version=settings.APP_VERSION,
        lifespan=lifespan,
        docs_url="/api/docs" if settings.DEBUG else None,
        redoc_url="/api/redoc" if settings.DEBUG else None,
    )

    # CORS — allows the React frontend to call this API
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register API routers
    app.include_router(v1_router)

    return app


# Uvicorn expects a module-level `app` variable
app = create_app()
