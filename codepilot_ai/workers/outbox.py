from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.infrastructure.database import get_session
from codepilot_ai.infrastructure.models import OutboxMessage

PublishFn = Callable[[str, str], Awaitable[None]]


async def publish_noop(topic: str, payload: str) -> None:
    """Placeholder publisher. Valkey Streams will replace this in the next task."""
    return None


async def drain_once(
    session: AsyncSession,
    *,
    batch_size: int,
    publish: PublishFn = publish_noop,
) -> int:
    rows = (
        (
            await session.execute(
                select(OutboxMessage)
                .where(OutboxMessage.published_at.is_(None))
                .order_by(OutboxMessage.created_at)
                .limit(batch_size)
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        await publish(row.topic, row.payload)
        row.published_at = datetime.now(timezone.utc)
        row.attempts += 1
    await session.commit()
    return len(rows)


async def run_outbox_worker(
    poll_interval: float,
    batch_size: int,
    publish: PublishFn = publish_noop,
) -> None:
    async for session in get_session():
        while True:
            processed = await drain_once(session, batch_size=batch_size, publish=publish)
            if processed == 0:
                await asyncio.sleep(poll_interval)
