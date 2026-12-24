from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from codepilot_ai.api.deps import DbSession, TenantDep
from codepilot_ai.infrastructure.models import Organization, Project

router = APIRouter(prefix="/orgs", tags=["tenancy"])


class OrganizationResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    description: str | None = Field(default=None, max_length=1000)


class ProjectResponse(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    slug: str
    description: str | None


@router.get("/me", response_model=OrganizationResponse)
async def get_my_org(tenant: TenantDep, session: DbSession) -> OrganizationResponse:
    from codepilot_ai.application.tenancy import ensure_org

    org = await ensure_org(session, tenant)
    return OrganizationResponse(id=org.id, name=org.name, slug=org.slug)


@router.post(
    "/{org_id}/projects",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_project(
    org_id: uuid.UUID,
    body: ProjectCreateRequest,
    tenant: TenantDep,
    session: DbSession,
) -> ProjectResponse:
    if org_id != tenant.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="organisation not found")
    org = await session.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="organisation not found")
    project = Project(
        org_id=org_id,
        name=body.name,
        slug=body.slug,
        description=body.description,
    )
    session.add(project)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="project slug already exists"
        ) from exc
    await session.refresh(project)
    return ProjectResponse(
        id=project.id,
        org_id=project.org_id,
        name=project.name,
        slug=project.slug,
        description=project.description,
    )
