import asyncio
import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from codepilot_ai.config import settings
from codepilot_ai.workers.outbox import drain_once

pytestmark = pytest.mark.skipif(
    os.getenv("CODEPILOT_RUN_DB_TESTS") != "1",
    reason="requires running PostgreSQL (set CODEPILOT_RUN_DB_TESTS=1)",
)


def test_drain_once_marks_messages_published() -> None:
    async def scenario() -> None:
        engine = create_async_engine(settings.database_url)
        published: list[tuple[str, str]] = []

        async def publish(topic: str, payload: str) -> None:
            published.append((topic, payload))

        try:
            async with engine.begin() as conn:
                org_id = uuid.uuid4()
                await conn.execute(
                    text("INSERT INTO organizations (id, name, slug) VALUES (:id, :name, :slug)"),
                    {"id": org_id, "name": "Test", "slug": f"test-{org_id}"},
                )
                for i in range(3):
                    await conn.execute(
                        text(
                            "INSERT INTO outbox_messages "
                            "(id, org_id, topic, payload, attempts, created_at) "
                            "VALUES (:id, :org_id, :topic, :payload, 0, :created_at)"
                        ),
                        {
                            "id": uuid.uuid4(),
                            "org_id": org_id,
                            "topic": "test.topic",
                            "payload": f"p{i}",
                            "created_at": datetime.now(timezone.utc),
                        },
                    )

            async with AsyncSession(engine, expire_on_commit=False) as session:
                count = await drain_once(session, batch_size=10, publish=publish)
                assert count == 3

            assert len(published) == 3
        finally:
            await engine.dispose()

    asyncio.run(scenario())
