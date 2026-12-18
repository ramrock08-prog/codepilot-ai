from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from codepilot_ai.api.deps import TenantDep
from codepilot_ai.domain.state_machine import InvalidTransitionError, RunStatus, assert_transition

router = APIRouter(prefix="/runs", tags=["runs"])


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
    created_at: datetime
    updated_at: datetime


class RunTransitionRequest(BaseModel):
    to_status: RunStatus
    reason: str | None = Field(default=None, max_length=1000)


# In-memory store for Phase 3 skeleton (DB-backed in next step).
_RUNS: dict[uuid.UUID, RunResponse] = {}


@router.post("", response_model=RunResponse, status_code=status.HTTP_201_CREATED)
async def create_run(body: RunCreateRequest, tenant: TenantDep) -> RunResponse:
    now = datetime.now(timezone.utc)
    run = RunResponse(
        id=uuid.uuid4(),
        tenant_id=tenant.tenant_id,
        project_id=body.project_id,
        goal=body.goal,
        status=RunStatus.QUEUED,
        version=1,
        created_at=now,
        updated_at=now,
    )
    _RUNS[run.id] = run
    return run


@router.get("/{run_id}", response_model=RunResponse)
async def get_run(run_id: uuid.UUID, tenant: TenantDep) -> RunResponse:
    run = _RUNS.get(run_id)
    if run is None or run.tenant_id != tenant.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    return run


@router.post("/{run_id}/transition", response_model=RunResponse)
async def transition_run(
    run_id: uuid.UUID, body: RunTransitionRequest, tenant: TenantDep
) -> RunResponse:
    run = _RUNS.get(run_id)
    if run is None or run.tenant_id != tenant.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    try:
        assert_transition(run.status, body.to_status)
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    updated = run.model_copy(
        update={
            "status": body.to_status,
            "version": run.version + 1,
            "updated_at": datetime.now(timezone.utc),
        }
    )
    _RUNS[run_id] = updated
    return updated
