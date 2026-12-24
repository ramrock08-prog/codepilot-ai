"""Small helper to bootstrap a tenant's default organisation and project."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.config import settings
from codepilot_ai.domain.auth import TenantContext
from codepilot_ai.infrastructure.models import Organization, Project


async def ensure_org(session: AsyncSession, tenant: TenantContext) -> Organization:
    org = await session.get(Organization, tenant.tenant_id)
    if org is not None:
        return org
    org = Organization(
        id=tenant.tenant_id,
        name=tenant.tenant_slug.replace("-", " ").title() or "Local",
        slug=tenant.tenant_slug,
        ai_policy=settings.default_ai_policy,
        allowed_providers=settings.default_allowed_providers,
    )
    session.add(org)
    try:
        await session.commit()
    except IntegrityError:
        # Another concurrent first request created the same tenant.
        await session.rollback()
        existing = await session.get(Organization, tenant.tenant_id)
        if existing is None:
            raise
        return existing
    await session.refresh(org)
    return org


async def ensure_default_project(session: AsyncSession, tenant: TenantContext) -> tuple[Organization, Project]:
    org = await ensure_org(session, tenant)
    result = await session.execute(
        select(Project).where(Project.org_id == org.id).order_by(Project.created_at.asc()).limit(1)
    )
    project = result.scalar_one_or_none()
    if project is None:
        project = Project(org_id=org.id, name="Default project", slug="default")
        session.add(project)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            result = await session.execute(
                select(Project)
                .where(Project.org_id == org.id)
                .order_by(Project.created_at.asc())
                .limit(1)
            )
            existing_project = result.scalar_one_or_none()
            if existing_project is None:
                raise
            return org, existing_project
        await session.refresh(project)
    return org, project
