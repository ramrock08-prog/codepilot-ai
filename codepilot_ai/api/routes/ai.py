"""AI, verification and static-analysis endpoints (Phases 7, 8, 10)."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from codepilot_ai.api.deps import DbSession, TenantDep
from codepilot_ai.application.ai_workflows import (
    add_artifact,
    add_event,
    analyze_run,
    generate_tests,
    get_latest_artifact,
    propose_patch,
    review_patch,
    unified_diff,
)
from codepilot_ai.application.model_errors import ModelGatewayError
from codepilot_ai.application.runs import get_run, transition_run
from codepilot_ai.application.static_analysis import scan_python_source
from codepilot_ai.application.tenancy import ensure_org
from codepilot_ai.application.verification import (
    VERDICT_FAILED,
    VERDICT_PARTIAL,
    VERDICT_VERIFIED,
    verify_patch,
)
from codepilot_ai.config import settings
from codepilot_ai.domain.state_machine import RunStatus, can_transition
from codepilot_ai.infrastructure.models import ModelCall, Organization, Run
from codepilot_ai.infrastructure.providers.factory import build_gateway, build_providers
from codepilot_ai.observability import metrics
from codepilot_ai.sandbox_runner.execution import sandbox_info

router = APIRouter(tags=["ai"])


class ReviewRequest(BaseModel):
    patched_code: str | None = Field(default=None, max_length=100000)


class VerifyRequest(BaseModel):
    patched_code: str | None = Field(default=None, max_length=100000)
    test_code: str | None = Field(default=None, max_length=100000)
    generated_tests: str | None = Field(default=None, max_length=100000)


class SecurityScanRequest(BaseModel):
    code: str | None = Field(default=None, max_length=100000)


class SolveRequest(BaseModel):
    max_attempts: int = Field(default=2, ge=1, le=3)


class AIPolicyRequest(BaseModel):
    ai_policy: str = Field(pattern=r"^(local_only|external_allowed)$")
    allowed_providers: list[str] = Field(default_factory=list)


async def _require_run(session: DbSession, tenant: TenantDep, run_id: uuid.UUID) -> Run:
    run = await get_run(session, org_id=tenant.tenant_id, run_id=run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found")
    return run


def _gateway_error(exc: ModelGatewayError) -> HTTPException:
    if exc.code == "budget_exceeded":
        return HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc))
    blocked = bool(exc.attempts) and all(a.get("outcome") == "blocked" for a in exc.attempts)
    if blocked:
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="AI provider blocked by tenant policy; enable external providers in settings or use Ollama",
        )
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


async def _apply_verification_status(
    session: DbSession,
    org_id: uuid.UUID,
    run: Run,
    verdict: str,
    *,
    reason: str,
) -> None:
    """Move the run to the status implied by the verification verdict."""
    if verdict == VERDICT_VERIFIED:
        if can_transition(run.status, RunStatus.RUNNING):
            run = await transition_run(
                session, org_id=org_id, run_id=run.id, target=RunStatus.RUNNING, reason=reason
            )
        if can_transition(run.status, RunStatus.SUCCEEDED):
            await transition_run(
                session, org_id=org_id, run_id=run.id, target=RunStatus.SUCCEEDED, reason=reason
            )
        else:
            await session.commit()
        return
    target: RunStatus | None = None
    if verdict == VERDICT_FAILED:
        target = RunStatus.FAILED
    elif verdict == VERDICT_PARTIAL:
        target = RunStatus.AWAITING_APPROVAL
    if target is not None and can_transition(run.status, target):
        await transition_run(
            session, org_id=org_id, run_id=run.id, target=target, reason=reason
        )
    else:
        await session.commit()


def _artifact_payload(artifact: Any) -> dict[str, Any]:
    content = json.loads(artifact.content)
    return {
        "id": str(artifact.id),
        "kind": artifact.kind,
        "created_at": artifact.created_at.isoformat() if artifact.created_at else None,
        "content": content,
    }


@router.post("/runs/{run_id}/analyze")
async def analyze_endpoint(run_id: uuid.UUID, tenant: TenantDep, session: DbSession) -> dict[str, Any]:
    run = await _require_run(session, tenant, run_id)
    gateway = build_gateway(session)
    try:
        artifact, _ = await analyze_run(session, gateway, run)
    except ModelGatewayError as exc:
        await session.rollback()
        raise _gateway_error(exc) from exc
    await session.commit()
    metrics.inc("ai_workflow_total", task="rca", outcome="ok")
    return _artifact_payload(artifact)


@router.post("/runs/{run_id}/propose-patch")
async def propose_patch_endpoint(
    run_id: uuid.UUID, tenant: TenantDep, session: DbSession
) -> dict[str, Any]:
    run = await _require_run(session, tenant, run_id)
    gateway = build_gateway(session)
    try:
        artifact, _ = await propose_patch(session, gateway, run)
    except ModelGatewayError as exc:
        await session.rollback()
        raise _gateway_error(exc) from exc
    await session.commit()
    metrics.inc("ai_workflow_total", task="repair", outcome="ok")
    return _artifact_payload(artifact)


@router.post("/runs/{run_id}/generate-tests")
async def generate_tests_endpoint(
    run_id: uuid.UUID, tenant: TenantDep, session: DbSession
) -> dict[str, Any]:
    run = await _require_run(session, tenant, run_id)
    gateway = build_gateway(session)
    try:
        artifact, _ = await generate_tests(session, gateway, run)
    except ModelGatewayError as exc:
        await session.rollback()
        raise _gateway_error(exc) from exc
    await session.commit()
    metrics.inc("ai_workflow_total", task="test_gen", outcome="ok")
    return _artifact_payload(artifact)


@router.post("/runs/{run_id}/review")
async def review_endpoint(
    run_id: uuid.UUID, tenant: TenantDep, session: DbSession, body: ReviewRequest | None = None
) -> dict[str, Any]:
    run = await _require_run(session, tenant, run_id)
    gateway = build_gateway(session)
    try:
        artifact, _ = await review_patch(
            session, gateway, run, patched_code=body.patched_code if body else None
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ModelGatewayError as exc:
        await session.rollback()
        raise _gateway_error(exc) from exc
    await session.commit()
    metrics.inc("ai_workflow_total", task="review", outcome="ok")
    return _artifact_payload(artifact)


@router.post("/runs/{run_id}/verify")
async def verify_endpoint(
    run_id: uuid.UUID, tenant: TenantDep, session: DbSession, body: VerifyRequest | None = None
) -> dict[str, Any]:
    run = await _require_run(session, tenant, run_id)
    original_code = run.source_code or run.goal
    request = body or VerifyRequest()

    patched_code = request.patched_code
    if not patched_code:
        patch_artifact = await get_latest_artifact(
            session, org_id=tenant.tenant_id, run_id=run_id, kind="patch"
        )
        if patch_artifact is not None:
            patched_code = str(json.loads(patch_artifact.content).get("patched_code") or "")
    if not patched_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="no patch to verify: provide patched_code or generate a patch proposal first",
        )

    generated_tests = request.generated_tests
    if generated_tests is None:
        tests_artifact = await get_latest_artifact(
            session, org_id=tenant.tenant_id, run_id=run_id, kind="tests"
        )
        if tests_artifact is not None:
            generated_tests = str(json.loads(tests_artifact.content).get("tests") or "")
    test_code = request.test_code if request.test_code is not None else (run.test_code or "")

    report = await asyncio.to_thread(
        verify_patch,
        original_code=original_code,
        patched_code=patched_code,
        test_code=test_code or "",
        generated_tests=generated_tests or None,
    )
    content = report.to_dict()
    content["patched_code"] = patched_code
    content["diff"] = unified_diff(original_code, patched_code)
    artifact = await add_artifact(
        session, org_id=tenant.tenant_id, run_id=run_id, kind="verification", content=content
    )
    await add_event(
        session,
        org_id=tenant.tenant_id,
        run_id=run_id,
        event_type=f"verification.{report.verdict}",
        payload={"artifact_id": str(artifact.id), "verdict": report.verdict, "summary": report.summary},
    )
    run.current_stage = f"verification:{report.verdict}"
    await session.flush()
    await _apply_verification_status(
        session,
        tenant.tenant_id,
        run,
        report.verdict,
        reason=f"verification_{report.verdict}",
    )
    metrics.inc("verifications_total", verdict=report.verdict)
    return {
        "id": str(artifact.id),
        "kind": "verification",
        "content": content,
        "verdict": report.verdict,
        "summary": report.summary,
        "checks": content["checks"],
    }


@router.post("/runs/{run_id}/solve")
async def solve_endpoint(
    run_id: uuid.UUID,
    tenant: TenantDep,
    session: DbSession,
    body: SolveRequest | None = None,
) -> dict[str, Any]:
    """Bounded repair loop: propose patch -> verify -> feed failures back -> retry."""
    run = await _require_run(session, tenant, run_id)
    test_code = run.test_code or ""
    if not test_code.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="solve requires test_code on the run so patches can be verified by execution",
        )
    original_code = run.source_code or run.goal
    max_attempts = body.max_attempts if body else 2
    feedback = ""
    attempts: list[dict[str, Any]] = []
    final_report = None
    final_patch_artifact = None

    for attempt_index in range(max_attempts):
        gateway = build_gateway(session)
        try:
            patch_artifact, _ = await propose_patch(
                session, gateway, run, prompt_version="repair-solve-v1", feedback=feedback
            )
        except ModelGatewayError as exc:
            await session.rollback()
            raise _gateway_error(exc) from exc
        patched_code = str(json.loads(patch_artifact.content).get("patched_code") or "")
        report = await asyncio.to_thread(
            verify_patch,
            original_code=original_code,
            patched_code=patched_code,
            test_code=test_code,
            generated_tests=None,
        )
        content = report.to_dict()
        content["patched_code"] = patched_code
        content["diff"] = unified_diff(original_code, patched_code)
        verification_artifact = await add_artifact(
            session,
            org_id=tenant.tenant_id,
            run_id=run_id,
            kind="verification",
            content=content,
        )
        await add_event(
            session,
            org_id=tenant.tenant_id,
            run_id=run_id,
            event_type=f"verification.{report.verdict}",
            payload={
                "artifact_id": str(verification_artifact.id),
                "verdict": report.verdict,
                "attempt": attempt_index + 1,
                "summary": report.summary,
            },
        )
        attempts.append(
            {
                "attempt": attempt_index + 1,
                "patch": _artifact_payload(patch_artifact),
                "verification": {
                    "id": str(verification_artifact.id),
                    "verdict": report.verdict,
                    "summary": report.summary,
                    "checks": content["checks"],
                },
            }
        )
        final_report = report
        final_patch_artifact = patch_artifact
        if report.verdict == VERDICT_VERIFIED:
            break
        feedback_parts = [report.summary]
        for check in report.checks:
            if check.status == "failed":
                feedback_parts.append(f"{check.level} {check.name}: {check.detail}")
                failures = (check.data or {}).get("patched", {}).get("test_failures")
                if failures:
                    feedback_parts.append("Failing tests: " + "; ".join(str(item) for item in failures))
        feedback = "\n".join(feedback_parts)

    assert final_report is not None and final_patch_artifact is not None
    run.current_stage = f"verification:{final_report.verdict}"
    await session.flush()
    await _apply_verification_status(
        session,
        tenant.tenant_id,
        run,
        final_report.verdict,
        reason=f"solve_{final_report.verdict}",
    )
    metrics.inc("solve_total", verdict=final_report.verdict)
    return {
        "run_id": str(run_id),
        "solved": final_report.verdict == VERDICT_VERIFIED,
        "final_verdict": final_report.verdict,
        "attempts": attempts,
    }


@router.post("/runs/{run_id}/security-scan")
async def security_scan_endpoint(
    run_id: uuid.UUID, tenant: TenantDep, session: DbSession, body: SecurityScanRequest | None = None
) -> dict[str, Any]:
    run = await _require_run(session, tenant, run_id)
    code = body.code if body else None
    if code is None:
        patch_artifact = await get_latest_artifact(
            session, org_id=tenant.tenant_id, run_id=run_id, kind="patch"
        )
        if patch_artifact is not None:
            code = str(json.loads(patch_artifact.content).get("patched_code") or "")
        else:
            code = run.source_code or run.goal
    report = await asyncio.to_thread(scan_python_source, code)
    content = report.to_dict()
    artifact = await add_artifact(
        session, org_id=tenant.tenant_id, run_id=run_id, kind="security", content=content
    )
    await add_event(
        session,
        org_id=tenant.tenant_id,
        run_id=run_id,
        event_type="security.scan",
        payload={
            "artifact_id": str(artifact.id),
            "finding_count": len(report.findings),
            "high_severity_count": report.high_severity_count,
        },
    )
    await session.commit()
    return {"id": str(artifact.id), "kind": "security", "content": content}


@router.get("/models/status")
async def models_status(tenant: TenantDep, session: DbSession) -> dict[str, Any]:
    org = await session.get(Organization, tenant.tenant_id)
    providers = build_providers(settings)
    ollama = providers.get("ollama")
    installed: list[str] | None = None
    if ollama is not None and hasattr(ollama, "list_models"):
        installed = await ollama.list_models()  # type: ignore[attr-defined]
    gateway = build_gateway(None, settings)
    profiles = {}
    for task in ("rca", "repair", "test_gen", "review"):
        profiles[task] = [
            {"provider": step.provider, "model": step.model} for step in gateway.profile_for(task)
        ]
    policy = org.ai_policy if org else "local_only"
    allowed = [p.strip() for p in (org.allowed_providers or "").split(",") if p.strip()] if org else []
    return {
        "active_provider": settings.ai_provider,
        "fallback_provider": settings.ai_fallback_provider or None,
        "providers": {
            "ollama": {
                "configured": True,
                "reachable": installed is not None,
                "url": settings.ollama_url,
                "model": settings.ollama_model,
                "model_installed": bool(installed and settings.ollama_model in installed),
                "installed_models": installed or [],
            },
            "groq": {
                "configured": bool(settings.groq_api_key),
                "model": settings.groq_model,
                "note": "external provider: requires tenant ai_policy=external_allowed and allowlist",
            },
            "gemini": {
                "configured": bool(settings.gemini_api_key),
                "model": settings.gemini_model,
                "note": "external OpenAI-compatible provider: requires tenant ai_policy=external_allowed and allowlist",
            },
        },
        "profiles": profiles,
        "tenant": {"ai_policy": policy, "allowed_providers": allowed},
        "sandbox": sandbox_info(settings),
    }


@router.get("/orgs/me/ai-policy")
async def get_ai_policy(tenant: TenantDep, session: DbSession) -> dict[str, Any]:
    org = await ensure_org(session, tenant)
    allowed = [p.strip() for p in (org.allowed_providers or "").split(",") if p.strip()]
    return {"ai_policy": org.ai_policy, "allowed_providers": allowed}


@router.patch("/orgs/me/ai-policy")
async def update_ai_policy(
    body: AIPolicyRequest, tenant: TenantDep, session: DbSession
) -> dict[str, Any]:
    org = await ensure_org(session, tenant)
    known = {"ollama", "groq", "gemini"}
    unknown = [provider for provider in body.allowed_providers if provider not in known]
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"unknown providers: {', '.join(unknown)}",
        )
    org.ai_policy = body.ai_policy
    org.allowed_providers = ",".join(sorted(set(body.allowed_providers)))
    await session.commit()
    return {"ai_policy": org.ai_policy, "allowed_providers": body.allowed_providers}


@router.get("/models/calls")
async def model_calls(
    tenant: TenantDep, session: DbSession, limit: int = 25
) -> list[dict[str, Any]]:
    result = await session.execute(
        select(ModelCall)
        .where(ModelCall.org_id == tenant.tenant_id)
        .order_by(ModelCall.created_at.desc())
        .limit(min(max(limit, 1), 100))
    )
    return [
        {
            "id": str(call.id),
            "run_id": str(call.run_id) if call.run_id else None,
            "task": call.task,
            "provider": call.provider,
            "model": call.model,
            "input_tokens": call.input_tokens,
            "output_tokens": call.output_tokens,
            "latency_ms": call.latency_ms,
            "estimated_cost": call.estimated_cost,
            "outcome": call.outcome,
            "error": call.error,
            "cached": call.cached,
            "created_at": call.created_at.isoformat() if call.created_at else None,
        }
        for call in result.scalars().all()
    ]
