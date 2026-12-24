"""Dashboard-facing workspace endpoints: projects, runs list, events, artifacts."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from codepilot_ai.api.deps import DbSession, TenantDep
from codepilot_ai.application.runs import get_run, list_runs
from codepilot_ai.application.tenancy import ensure_default_project, ensure_org
from codepilot_ai.infrastructure.models import Project, RunArtifact, RunEvent

router = APIRouter(tags=["workspace"])


class ProjectOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    slug: str
    description: str | None = None


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    description: str | None = Field(default=None, max_length=1000)


class RunSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    goal: str
    source_code: str | None = None
    test_code: str | None = None
    status: str
    version: int
    current_stage: str | None = None
    created_at: datetime
    updated_at: datetime


class EventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    payload: Any = None
    created_at: datetime


class ArtifactOut(BaseModel):
    id: uuid.UUID
    kind: str
    content: Any
    created_at: datetime


def _load(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


@router.get("/projects", response_model=list[ProjectOut])
async def list_projects(tenant: TenantDep, session: DbSession) -> list[ProjectOut]:
    org, _ = await ensure_default_project(session, tenant)
    result = await session.execute(
        select(Project).where(Project.org_id == org.id).order_by(Project.created_at.asc())
    )
    return [
        ProjectOut(
            id=p.id, org_id=p.org_id, name=p.name, slug=p.slug, description=p.description
        )
        for p in result.scalars().all()
    ]


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project_workspace(
    body: ProjectIn, tenant: TenantDep, session: DbSession
) -> ProjectOut:
    org = await ensure_org(session, tenant)
    existing = await session.execute(
        select(Project).where(Project.org_id == org.id, Project.slug == body.slug)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="project slug already exists")
    project = Project(org_id=org.id, name=body.name, slug=body.slug, description=body.description)
    session.add(project)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="project slug already exists"
        ) from exc
    await session.refresh(project)
    return ProjectOut(
        id=project.id,
        org_id=project.org_id,
        name=project.name,
        slug=project.slug,
        description=project.description,
    )


@router.get("/runs", response_model=list[RunSummary])
async def list_runs_endpoint(
    tenant: TenantDep,
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[RunSummary]:
    runs = await list_runs(session, org_id=tenant.tenant_id, limit=limit)
    return [
        RunSummary(
            id=run.id,
            project_id=run.project_id,
            goal=run.goal,
            source_code=run.source_code,
            test_code=run.test_code,
            status=run.status,
            version=run.version,
            current_stage=run.current_stage,
            created_at=run.created_at,
            updated_at=run.updated_at,
        )
        for run in runs
    ]


@router.get("/runs/{run_id}/events", response_model=list[EventOut])
async def list_run_events(
    run_id: uuid.UUID, tenant: TenantDep, session: DbSession
) -> list[EventOut]:
    run = await get_run(session, org_id=tenant.tenant_id, run_id=run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    result = await session.execute(
        select(RunEvent)
        .where(RunEvent.run_id == run_id, RunEvent.org_id == tenant.tenant_id)
        .order_by(RunEvent.created_at.asc())
    )
    return [
        EventOut(id=e.id, event_type=e.event_type, payload=_load(e.payload), created_at=e.created_at)
        for e in result.scalars().all()
    ]


@router.get("/runs/{run_id}/artifacts", response_model=list[ArtifactOut])
async def list_run_artifacts(
    run_id: uuid.UUID, tenant: TenantDep, session: DbSession
) -> list[ArtifactOut]:
    run = await get_run(session, org_id=tenant.tenant_id, run_id=run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    result = await session.execute(
        select(RunArtifact)
        .where(RunArtifact.run_id == run_id, RunArtifact.org_id == tenant.tenant_id)
        .order_by(RunArtifact.created_at.asc())
    )
    return [
        ArtifactOut(id=a.id, kind=a.kind, content=_load(a.content), created_at=a.created_at)
        for a in result.scalars().all()
    ]
