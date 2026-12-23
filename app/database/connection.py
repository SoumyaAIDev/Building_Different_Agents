"""Database engines and sessions.

- FastAPI uses the ASYNC engine (asyncpg) so requests don't block each other.
- The Celery worker uses the SYNC engine (psycopg) because its tasks are plain functions.
Both talk to the same PostgreSQL database and use the same models.
"""

from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

# ---------- Async (FastAPI) ----------
engine: AsyncEngine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    expire_on_commit=False,
)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Give one session to a request, and always close it afterwards."""
    async with AsyncSessionLocal() as session:
        yield session


# ---------- Sync (Celery worker) ----------
@lru_cache
def get_sync_engine() -> Engine:
    """Created only when first needed, so the API never opens sync connections."""
    return create_engine(
        settings.sync_database_url,
        pool_pre_ping=True,
        pool_size=5,
    )


@lru_cache
def _sync_session_factory() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_sync_engine(),
        expire_on_commit=False,
    )


@contextmanager
def sync_session() -> Iterator[Session]:
    """Usage: `with sync_session() as session: ...` (always closed afterwards)."""
    session = _sync_session_factory()()
    try:
        yield session
    finally:
        session.close()