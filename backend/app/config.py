"""
Application configuration via environment variables.

Uses Pydantic Settings, which automatically reads from env vars (or .env file).
If a required variable is missing, the app crashes on startup with a clear error
instead of failing mysteriously at runtime.

Usage:
    from app.config import settings
    print(settings.DATABASE_URL)
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration for the InterviewIQ backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # --- App ---
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False

    # --- Database (PostgreSQL) ---
    DATABASE_URL: str = "postgresql+asyncpg://interviewiq:interviewiq_dev@postgres:5432/interviewiq"

    # --- Cache (Redis) ---
    REDIS_URL: str = "redis://redis:6379/0"

    # --- CORS ---
    # Comma-separated origins, e.g. "http://localhost:5173,http://localhost:3000"
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    # --- Claude API (Phase 1) ---
    ANTHROPIC_API_KEY: str = ""

    # --- AWS (Phase 1+) ---
    AWS_REGION: str = "us-east-1"
    AWS_S3_BUCKET: str = ""
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""


# Singleton — import this everywhere
settings = Settings()
