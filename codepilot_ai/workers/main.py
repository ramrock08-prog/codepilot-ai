from __future__ import annotations

import asyncio

from codepilot_ai.config import settings
from codepilot_ai.infrastructure.queue import publish_stream
from codepilot_ai.workers.outbox import run_outbox_worker


async def main() -> None:
    await run_outbox_worker(
        poll_interval=settings.outbox_poll_interval_seconds,
        batch_size=settings.outbox_batch_size,
        publish=publish_stream,
    )


if __name__ == "__main__":
    asyncio.run(main())
