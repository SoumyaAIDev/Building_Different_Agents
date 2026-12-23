"""Health check: tells Docker and you whether the API's services are reachable."""

import asyncio
import logging

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import text

from app.core.config import get_settings
from app.database.connection import engine

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

CHECK_TIMEOUT_SECONDS = 3


class HealthResponse(BaseModel):
    """Shape of the /api/health response."""

    status: str  # "ok" or "degraded"
    database: bool
    redis: bool


async def check_database() -> bool:
    """Run 'SELECT 1' on PostgreSQL. True means the database answered."""
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        # any failure means "not healthy"
        logger.warning("Database health check failed: %s", exc)
        return False


async def check_redis() -> bool:
    """Send PING to Redis. True means Redis answered."""
    client = Redis.from_url(get_settings().redis_url)

    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
            return bool(await client.ping())
    except Exception as exc:
        logger.warning("Redis health check failed: %s", exc)
        return False
    finally:
        await client.aclose()


@router.get("/health", response_model=HealthResponse)
async def health() -> JSONResponse:
    """Return 200 when everything is reachable, 503 when something is down."""
    db_ok, redis_ok = await asyncio.gather(
        check_database(),
        check_redis(),
    )

    healthy = db_ok and redis_ok

    body = HealthResponse(
        status="ok" if healthy else "degraded",
        database=db_ok,
        redis=redis_ok,
    )

    return JSONResponse(
        status_code=(
            status.HTTP_200_OK
            if healthy
            else status.HTTP_503_SERVICE_UNAVAILABLE
        ),
        content=body.model_dump(),
    )