from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from codepilot_ai.config import settings


class Base(DeclarativeBase):
    pass


def create_engine(url: str | None = None, *, pool: bool = True) -> AsyncEngine:
    return create_async_engine(
        url or settings.database_url,
        echo=False,
        poolclass=None if pool else NullPool,
    )


engine: AsyncEngine = create_engine()


async def get_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
