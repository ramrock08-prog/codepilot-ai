import asyncio
import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from codepilot_ai.application.ingest import create_snapshot, list_files, list_symbols
from codepilot_ai.domain.snapshot import build_snapshot
from codepilot_ai.infrastructure.database import Base
from codepilot_ai.infrastructure.models import Organization, Project, Repository


def test_create_snapshot_persists_files(tmp_path: Path) -> None:
    async def scenario() -> None:
        (tmp_path / "app.py").write_text("def f():\n    pass\n")
        bundle = build_snapshot(tmp_path)
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with AsyncSession(engine, expire_on_commit=False) as session:
                org_id = uuid.uuid4()
                project_id = uuid.uuid4()
                repository_id = uuid.uuid4()
                session.add(Organization(id=org_id, name="Test", slug="test"))
                session.add(
                    Project(id=project_id, org_id=org_id, name="Test", slug="test")
                )
                session.add(
                    Repository(
                        id=repository_id,
                        org_id=org_id,
                        project_id=project_id,
                        name="sample",
                        source_type="local_path",
                        source_url=str(tmp_path),
                    )
                )
                await session.commit()

                snapshot = await create_snapshot(
                    session,
                    org_id=org_id,
                    repository_id=repository_id,
                    bundle=bundle,
                    commit_sha=None,
                )
                assert snapshot.status == "ready"
                files = await list_files(
                    session, org_id=org_id, snapshot_id=snapshot.id
                )
                assert [item.path for item in files] == [
                    item.path for item in bundle.files
                ]
                symbols = await list_symbols(
                    session, org_id=org_id, snapshot_id=snapshot.id
                )
                assert len(symbols) > 0
                assert all(item.kind in ("class", "function") for item in symbols)
        finally:
            await engine.dispose()

    asyncio.run(scenario())
