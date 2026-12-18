from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from codepilot_ai.api.deps import get_session
from codepilot_ai.api.main import create_app
from codepilot_ai.config import settings
from codepilot_ai.infrastructure.database import Base


@pytest.fixture()
def db_url(tmp_path) -> str:
    return f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"


@pytest.fixture()
def tenant_id() -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "codepilot:tenant:local")


@pytest.fixture()
def project_id(db_url: str, tenant_id: uuid.UUID) -> uuid.UUID:
    async def seed() -> uuid.UUID:
        engine = create_async_engine(db_url)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with AsyncSession(engine, expire_on_commit=False) as session:
                project = uuid.uuid4()
                await session.execute(
                    text("INSERT INTO organizations (id, name, slug) VALUES (:id, :name, :slug)"),
                    {"id": str(tenant_id), "name": "Local", "slug": "local"},
                )
                await session.execute(
                    text(
                        "INSERT INTO projects (id, org_id, name, slug) "
                        "VALUES (:id, :org_id, :name, :slug)"
                    ),
                    {"id": str(project), "org_id": str(tenant_id), "name": "Local", "slug": "local"},
                )
                await session.commit()
                return project
        finally:
            await engine.dispose()

    return asyncio.run(seed())


@pytest.fixture()
def client(db_url: str, tenant_id: uuid.UUID, project_id: uuid.UUID) -> Iterator[TestClient]:
    engine = create_async_engine(db_url)

    async def override_get_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = override_get_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

    asyncio.run(engine.dispose())


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.api_key}"}
