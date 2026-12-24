from __future__ import annotations

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from codepilot_ai.api.deps import DbSession
from codepilot_ai.infrastructure.queue import get_redis

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(session: DbSession, response: Response) -> dict[str, str]:
    checks: dict[str, str] = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "error"

    from codepilot_ai.config import settings

    if not settings.valkey_url:
        checks["valkey"] = "not_configured"
    else:
        try:
            redis_client = await anext(get_redis())
            await redis_client.ping()
            checks["valkey"] = "ok"
        except Exception:
            # The API still serves reads, writes and AI workflows without Valkey;
            # the outbox worker is the only consumer that needs it.
            checks["valkey"] = "optional_unavailable"

    if checks.get("database") != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return checks
