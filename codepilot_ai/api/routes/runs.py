from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Header, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from codepilot_ai.api.deps import DbSession, TenantDep
from codepilot_ai.application.idempotency import (
    IdempotencyKeyConflictError,
    InvalidIdempotencyKeyError,
    lookup,
    request_hash,
    save,
    validate_key,
)
from codepilot_ai.application.runs import (
    RunNotFoundError,
    VersionConflictError,
    create_run,
    get_run,
    transition_run,
)
from codepilot_ai.domain.state_machine import InvalidTransitionError, RunStatus
from codepilot_ai.infrastructure.models import Run

router = APIRouter(prefix="/runs", tags=["runs"])
org_runs_router = APIRouter(prefix="/orgs/{org_id}/runs", tags=["runs"])


class RunCreateRequest(BaseModel):
    project_id: uuid.UUID
    goal: str = Field(min_length=1, max_length=2000)


class RunResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    goal: str
    status: RunStatus
    version: int
    current_stage: str | None
    created_at: datetime
    updated_at: datetime


class RunTransitionRequest(BaseModel):
    to_status: RunStatus
    reason: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = Field(default=None, ge=1)


def _to_response(run: Run) -> RunResponse:
    return RunResponse(
        id=run.id,
        tenant_id=run.org_id,
        project_id=run.project_id,
        goal=run.goal,
        status=RunStatus(run.status),
        version=run.version,
        current_stage=run.current_stage,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


async def _create_run(
    body: RunCreateRequest,
    tenant: TenantDep,
    session: DbSession,
    response: Response,
    idempotency_key: str | None,
    org_id: uuid.UUID | None = None,
) -> RunResponse | dict[str, object]:
    target_org = org_id or tenant.tenant_id
    if target_org != tenant.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="organisation not found")

    try:
        key = validate_key(idempotency_key)
    except InvalidIdempotencyKeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    request_body = body.model_dump(mode="json")
    digest = request_hash({"body": request_body, "org_id": str(target_org)})
    try:
        prior = await lookup(
            session,
            org_id=target_org,
            scope="runs.create",
            key=key,
            digest=digest,
        )
    except IdempotencyKeyConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if prior.replay and prior.body is not None:
        response.headers["Idempotent-Replayed"] = "true"
        response.status_code = prior.status_code or status.HTTP_201_CREATED
        return prior.body

    try:
        run = await create_run(
            session,
            org_id=target_org,
            project_id=body.project_id,
            goal=body.goal,
        )
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="project does not exist in this organisation",
        ) from exc
    result = _to_response(run)
    await save(
        session,
        org_id=target_org,
        scope="runs.create",
        key=key,
        digest=digest,
        status_code=status.HTTP_201_CREATED,
        body=result.model_dump(mode="json"),
    )
    return result


@router.post("", response_model=RunResponse, status_code=status.HTTP_201_CREATED)
async def create_run_endpoint(
    body: RunCreateRequest,
    tenant: TenantDep,
    session: DbSession,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> RunResponse | dict[str, object]:
    return await _create_run(body, tenant, session, response, idempotency_key)


@org_runs_router.post("", response_model=RunResponse, status_code=status.HTTP_201_CREATED)
async def create_org_run_endpoint(
    org_id: uuid.UUID,
    body: RunCreateRequest,
    tenant: TenantDep,
    session: DbSession,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> RunResponse | dict[str, object]:
    return await _create_run(body, tenant, session, response, idempotency_key, org_id=org_id)


@router.get("/{run_id}", response_model=RunResponse)
async def get_run_endpoint(
    run_id: uuid.UUID,
    tenant: TenantDep,
    session: DbSession,
) -> RunResponse:
    run = await get_run(session, org_id=tenant.tenant_id, run_id=run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    return _to_response(run)


@router.post("/{run_id}/transition", response_model=RunResponse)
async def transition_run_endpoint(
    run_id: uuid.UUID,
    body: RunTransitionRequest,
    tenant: TenantDep,
    session: DbSession,
) -> RunResponse:
    try:
        run = await transition_run(
            session,
            org_id=tenant.tenant_id,
            run_id=run_id,
            target=body.to_status,
            reason=body.reason,
            expected_version=body.expected_version,
        )
    except RunNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found") from exc
    except VersionConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _to_response(run)
