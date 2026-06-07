"""
Async SQLAlchemy database engine and session management.

You know SQLAlchemy for synchronous queries. The async version is almost identical,
but uses `asyncpg` under the hood for non-blocking I/O. This matters because FastAPI
is async — a slow query in sync mode would block ALL other requests.

Key components:
    - engine: The connection pool (created once, reused everywhere)
    - async_session_factory: Creates new database sessions
    - get_db(): FastAPI dependency that gives each request its own session

Usage in a FastAPI route:
    @router.get("/users")
    async def list_users(db: AsyncSession = Depends(get_db)):
        result = await db.execute(select(User))
        return result.scalars().all()
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

# The engine manages the connection pool.
# echo=True in debug mode prints all SQL queries to stdout — useful for development.
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,  # Checks connections are alive before using them
)

# Session factory — creates new sessions (like cursor objects in raw psycopg2).
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Don't expire objects after commit (avoids lazy-load errors)
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that provides a database session per request.

    The session auto-closes when the request finishes (via the `finally` block).
    If the route raises an exception, the session rolls back automatically.

    Usage:
        @router.get("/example")
        async def example(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
