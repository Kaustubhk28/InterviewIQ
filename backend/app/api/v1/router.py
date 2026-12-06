"""
V1 API router — aggregates all v1 endpoint routers.

As the project grows, each feature gets its own router file (e.g., sessions.py,
questions.py) and gets included here. This keeps main.py clean.

Why /api/v1/ prefix?
    API versioning from day one. If we ever need breaking changes, we add /api/v2/
    without breaking existing clients. It costs nothing now and saves headaches later.
"""

from fastapi import APIRouter

from app.api.v1.analysis import router as analysis_router
from app.api.v1.health import router as health_router
from app.api.v1.jd import router as jd_router
from app.api.v1.sessions import router as sessions_router
from app.api.v1.stories import router as stories_router
from app.api.v1.users import router as users_router
from app.api.v1.voice import router as voice_router

v1_router = APIRouter(prefix="/api/v1")
v1_router.include_router(health_router)
v1_router.include_router(users_router)
v1_router.include_router(jd_router)
v1_router.include_router(analysis_router)
v1_router.include_router(sessions_router)
v1_router.include_router(stories_router)
v1_router.include_router(voice_router)
