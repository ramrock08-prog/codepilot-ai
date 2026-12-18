from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.domain.python_symbols import extract_python_symbols
from codepilot_ai.domain.snapshot import SnapshotBundle
from codepilot_ai.infrastructure.models import File, Repository, Snapshot, Symbol


async def create_snapshot(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    repository_id: uuid.UUID,
    bundle: SnapshotBundle,
    commit_sha: str | None = None,
) -> Snapshot:
    repo = await session.get(Repository, repository_id)
    if repo is None or repo.org_id != org_id:
        raise ValueError("repository not found in organisation")

    snapshot = Snapshot(
        org_id=org_id,
        repository_id=repository_id,
        commit_sha=commit_sha,
        content_hash=bundle.content_hash,
        size_bytes=bundle.size_bytes,
        file_count=bundle.file_count,
        status="ready",
    )
    session.add(snapshot)
    await session.flush()

    for item in bundle.files:
        content = item.content.decode("utf-8", errors="replace") if not item.is_binary else ""
        file_entry = File(
            org_id=org_id,
            snapshot_id=snapshot.id,
            path=item.path,
            blob_hash=item.blob_hash,
            language=item.language,
            size_bytes=item.size_bytes,
            line_count=item.line_count,
            is_binary=item.is_binary,
            content=content,
        )
        session.add(file_entry)
        await session.flush()
        if item.language == "python":
            for symbol in extract_python_symbols(item.content, item.path):
                session.add(
                    Symbol(
                        org_id=org_id,
                        snapshot_id=snapshot.id,
                        file_id=file_entry.id,
                        name=symbol.name,
                        qualified_name=symbol.qualified_name,
                        kind=symbol.kind,
                        start_row=symbol.start_row,
                        start_col=symbol.start_col,
                        end_row=symbol.end_row,
                        end_col=symbol.end_col,
                    )
                )
    await session.commit()
    await session.refresh(snapshot)
    return snapshot


async def list_files(
    session: AsyncSession, *, org_id: uuid.UUID, snapshot_id: uuid.UUID
) -> list[File]:
    result = await session.execute(
        select(File)
        .where(File.org_id == org_id, File.snapshot_id == snapshot_id)
        .order_by(File.path)
    )
    return list(result.scalars().all())


async def list_symbols(
    session: AsyncSession, *, org_id: uuid.UUID, snapshot_id: uuid.UUID
) -> list[Symbol]:
    result = await session.execute(
        select(Symbol)
        .where(Symbol.org_id == org_id, Symbol.snapshot_id == snapshot_id)
        .order_by(Symbol.file_id, Symbol.qualified_name)
    )
    return list(result.scalars().all())
