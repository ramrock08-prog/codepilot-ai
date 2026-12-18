from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.config import settings
from codepilot_ai.domain.auth import TenantContext
from codepilot_ai.infrastructure.database import get_session

# Dev-only static bearer token auth. Real auth (OIDC/service tokens) comes later.
# Tenant is derived from a header for now; later it will come from token claims.


async def get_tenant_context(
    authorization: Annotated[str | None, Header()] = None,
    x_tenant_id: Annotated[str | None, Header()] = None,
    x_tenant_slug: Annotated[str | None, Header()] = None,
) -> TenantContext:
    token = _bearer_token(authorization)
    if token != settings.api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")

    slug = x_tenant_slug or settings.default_tenant_slug
    tenant_id = _parse_tenant_id(x_tenant_id) if x_tenant_id else _stable_uuid_for_slug(slug)
    return TenantContext(tenant_id=tenant_id, tenant_slug=slug, subject="api-key:dev")


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def _parse_tenant_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid X-Tenant-Id") from exc


def _stable_uuid_for_slug(slug: str) -> uuid.UUID:
    # Deterministic dev-only mapping so local calls are stable without a DB lookup.
    return uuid.uuid5(uuid.NAMESPACE_URL, f"codepilot:tenant:{slug}")


TenantDep = Annotated[TenantContext, Depends(get_tenant_context)]
DbSession = Annotated[AsyncSession, Depends(get_session)]
