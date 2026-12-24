from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Header, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from codepilot_ai.api.deps import DbSession, TenantDep
from codepilot_ai.application.ai_workflows import get_latest_artifact, unified_diff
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
    execute_sandbox,
    get_run,
    transition_run,
)
from codepilot_ai.domain.patch_execution import apply_patch
from codepilot_ai.domain.state_machine import InvalidTransitionError, RunStatus
from codepilot_ai.domain.verdicts import determine_verdict
from codepilot_ai.infrastructure.models import Run

router = APIRouter(prefix="/runs", tags=["runs"])
org_runs_router = APIRouter(prefix="/orgs/{org_id}/runs", tags=["runs"])


class RunCreateRequest(BaseModel):
    project_id: uuid.UUID
    goal: str = Field(min_length=1, max_length=2000)
    source_code: str | None = Field(default=None, max_length=100000)
    test_code: str | None = Field(default=None, max_length=100000)


class RunResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    project_id: uuid.UUID
    goal: str
    source_code: str | None = None
    test_code: str | None = None
    status: RunStatus
    version: int
    current_stage: str | None
    created_at: datetime
    updated_at: datetime


class RunUpdateRequest(BaseModel):
    goal: str | None = Field(default=None, min_length=1, max_length=2000)
    source_code: str | None = Field(default=None, max_length=100000)
    test_code: str | None = Field(default=None, max_length=100000)


class RunTransitionRequest(BaseModel):
    to_status: RunStatus
    reason: str | None = Field(default=None, max_length=1000)
    expected_version: int | None = Field(default=None, ge=1)


class SandboxExecuteRequest(BaseModel):
    code: str | None = Field(default=None, max_length=100000)
    test_code: str | None = Field(default=None, max_length=100000)
    timeout: int = Field(default=20, ge=1, le=60)


class PatchExecuteRequest(BaseModel):
    patch: str | None = Field(default=None, max_length=100000)
    patched_code: str | None = Field(default=None, max_length=100000)
    test_code: str | None = Field(default=None, max_length=100000)
    timeout: int = Field(default=20, ge=1, le=60)


def _to_response(run: Run) -> RunResponse:
    return RunResponse(
        id=run.id,
        tenant_id=run.org_id,
        project_id=run.project_id,
        goal=run.goal,
        source_code=run.source_code,
        test_code=run.test_code,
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
            source_code=body.source_code,
            test_code=body.test_code,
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


@router.patch("/{run_id}", response_model=RunResponse)
async def update_run_endpoint(
    run_id: uuid.UUID,
    body: RunUpdateRequest,
    tenant: TenantDep,
    session: DbSession,
) -> RunResponse:
    run = await get_run(session, org_id=tenant.tenant_id, run_id=run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    fields = body.model_dump(exclude_unset=True)
    for name in ("goal", "source_code", "test_code"):
        if name in fields:
            setattr(run, name, fields[name])
    await session.commit()
    await session.refresh(run)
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


@router.post("/{run_id}/sandbox-execute")
async def sandbox_execute_endpoint(
    run_id: uuid.UUID,
    tenant: TenantDep,
    session: DbSession,
    body: SandboxExecuteRequest | None = None,
) -> dict[str, object]:
    run = await get_run(session, org_id=tenant.tenant_id, run_id=run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    request = body or SandboxExecuteRequest()
    code = request.code if request.code is not None else (run.source_code or run.goal)
    if not code.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code field is required")
    test_code = request.test_code if request.test_code is not None else run.test_code
    result = await execute_sandbox(
        session,
        org_id=tenant.tenant_id,
        run_id=run_id,
        code=code,
        test_code=test_code,
        timeout=request.timeout,
    )
    payload = result.to_dict()
    verdict = determine_verdict(result, extract_symptom_flag=True)
    payload["verdict"] = verdict.verdict.value
    payload["verdict_reason"] = verdict.reason
    payload["severity"] = verdict.severity
    return payload


@router.post("/{run_id}/patch-execute")
async def patch_execute_endpoint(
    run_id: uuid.UUID,
    tenant: TenantDep,
    session: DbSession,
    body: PatchExecuteRequest | None = None,
) -> dict[str, object]:
    run = await get_run(session, org_id=tenant.tenant_id, run_id=run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    request = body or PatchExecuteRequest()
    original = run.source_code or run.goal
    patched_code = request.patched_code
    if not patched_code and request.patch:
        patch_result = apply_patch(original, request.patch, method="unified")
        if not patch_result.success:
            return {
                "success": False,
                "errors": patch_result.errors,
                "unchanged": patch_result.unchanged,
            }
        patched_code = patch_result.patched_code
    if not patched_code:
        artifact = await get_latest_artifact(
            session, org_id=tenant.tenant_id, run_id=run_id, kind="patch"
        )
        if artifact is not None:
            import json

            patched_code = str(json.loads(artifact.content).get("patched_code") or "")
    if not patched_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="provide patched_code, patch, or generate a patch proposal first",
        )
    try:
        result = await execute_sandbox(
            session,
            org_id=tenant.tenant_id,
            run_id=run_id,
            code=patched_code,
            test_code=request.test_code or run.test_code,
            timeout=request.timeout,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc
    return {
        "success": True,
        "patched_code": patched_code,
        "diff": unified_diff(original, patched_code),
        "execution": result.to_dict(),
    }
