"""Shared dependencies for routes (dependency injection).

Routes ask for what they need, e.g. `session: DbSession`,
and FastAPI creates it, passes it in, and cleans it up.
"""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.connection import get_session

DbSession = Annotated[AsyncSession, Depends(get_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]