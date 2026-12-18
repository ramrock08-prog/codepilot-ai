from __future__ import annotations

import hashlib
import json
import string
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.infrastructure.models import IdempotencyKey

VISIBLE_ASCII = set(string.printable) - set(string.whitespace)


class InvalidIdempotencyKeyError(ValueError):
    pass


class IdempotencyKeyConflictError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class IdempotencyResult:
    replay: bool
    status_code: int | None = None
    body: dict[str, object] | None = None


def validate_key(value: str | None) -> str:
    if value is None or not (8 <= len(value) <= 128):
        raise InvalidIdempotencyKeyError("Idempotency-Key must be 8-128 visible ASCII characters")
    if not all(char in VISIBLE_ASCII for char in value):
        raise InvalidIdempotencyKeyError("Idempotency-Key must be visible ASCII")
    return value


def request_hash(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


async def lookup(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    scope: str,
    key: str,
    digest: str,
) -> IdempotencyResult:
    result = await session.execute(
        select(IdempotencyKey).where(
            IdempotencyKey.org_id == org_id,
            IdempotencyKey.scope == scope,
            IdempotencyKey.key == key,
        )
    )
    record = result.scalar_one_or_none()
    if record is None:
        return IdempotencyResult(replay=False)
    if record.request_hash != digest:
        raise IdempotencyKeyConflictError("Idempotency-Key was used with a different request")
    return IdempotencyResult(
        replay=True,
        status_code=record.response_status,
        body=json.loads(record.response_body) if record.response_body else None,
    )


async def save(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    scope: str,
    key: str,
    digest: str,
    status_code: int,
    body: dict[str, object],
) -> None:
    session.add(
        IdempotencyKey(
            org_id=org_id,
            scope=scope,
            key=key,
            request_hash=digest,
            response_status=status_code,
            response_body=json.dumps(body, sort_keys=True, default=str),
        )
    )
    await session.commit()
