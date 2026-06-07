"""
Pydantic schemas for the health check endpoint.

Schemas define the shape of API responses. They're separate from SQLAlchemy models
because the API layer and DB layer serve different purposes — you don't want to
expose internal DB columns (like password_hash) in API responses.
"""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response schema for GET /api/v1/health."""

    status: str
    version: str
    database: str
    redis: str
