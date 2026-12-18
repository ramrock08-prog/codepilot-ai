import asyncio
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from codepilot_ai.application.runs import create_run, get_run, transition_run
from codepilot_ai.domain.state_machine import RunStatus
from codepilot_ai.infrastructure.database import Base


def test_create_transition_persists_events_and_outbox() -> None:
    async def scenario() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                org_id = uuid.uuid4()
                project_id = uuid.uuid4()
                await session.execute(
                    text("INSERT INTO organizations (id, name, slug) VALUES (:id, :name, :slug)"),
                    {"id": str(org_id), "name": "Test", "slug": "test"},
                )
                await session.execute(
                    text(
                        "INSERT INTO projects (id, org_id, name, slug) "
                        "VALUES (:id, :org_id, :name, :slug)"
                    ),
                    {
                        "id": str(project_id),
                        "org_id": str(org_id),
                        "name": "Test",
                        "slug": "test",
                    },
                )
                await session.commit()

                run = await create_run(
                    session, org_id=org_id, project_id=project_id, goal="fix bug"
                )
                assert run.status == RunStatus.QUEUED.value
                assert (await get_run(session, org_id=org_id, run_id=run.id)) is not None

                updated = await transition_run(
                    session,
                    org_id=org_id,
                    run_id=run.id,
                    target=RunStatus.RUNNING,
                    expected_version=1,
                )
                assert updated.status == RunStatus.RUNNING.value
                assert updated.version == 2

                events = (await session.execute(text("SELECT event_type FROM run_events"))).scalars().all()
                assert "run.queued" in events
                assert "run.running" in events
                topics = (await session.execute(text("SELECT topic FROM outbox_messages"))).scalars().all()
                assert "run.created" in topics
                assert "run.status_changed" in topics
        finally:
            await engine.dispose()

    asyncio.run(scenario())
