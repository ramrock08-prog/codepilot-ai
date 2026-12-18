from __future__ import annotations

import json
from collections.abc import AsyncIterator

import redis.asyncio as redis

from codepilot_ai.config import settings


def create_redis(url: str | None = None) -> redis.Redis:
    return redis.from_url(url or settings.valkey_url, decode_responses=True)


redis_client: redis.Redis = create_redis()


async def get_redis() -> AsyncIterator[redis.Redis]:
    yield redis_client


async def publish_stream(topic: str, payload: str) -> None:
    """Publish an outbox payload to a Valkey Stream.

    The stream name is namespaced by topic. Fields are JSON-safe strings so
    consumers can parse the `payload` field without schema coupling.
    """
    await redis_client.xadd(
        f"codepilot:outbox:{topic}",
        {"payload": payload, "topic": topic},
    )


async def publish_stream_from(client: redis.Redis, topic: str, payload: str) -> None:
    await client.xadd(
        f"codepilot:outbox:{topic}",
        {"payload": json.dumps({"topic": topic, "body": payload}, sort_keys=True), "topic": topic},
    )
