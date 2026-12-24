from __future__ import annotations

import json
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.domain.state_machine import RunStatus, assert_transition, can_transition
from codepilot_ai.domain.symptom_extraction import extract_symptom
from codepilot_ai.domain.verdicts import Verdict, VerificationVerdict, determine_verdict
from codepilot_ai.infrastructure.models import OutboxMessage, Run, RunArtifact, RunEvent
from codepilot_ai.observability import metrics
from codepilot_ai.sandbox_runner.execution import ExecutionResult, execute_code, execute_with_tests


async def create_run(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    goal: str,
    source_code: str | None = None,
    test_code: str | None = None,
) -> Run:
    run = Run(
        org_id=org_id,
        project_id=project_id,
        goal=goal,
        source_code=source_code,
        test_code=test_code,
        status=RunStatus.QUEUED.value,
    )
    session.add(run)
    await session.flush()
    await _append_event(session, run, "run.queued", {"goal": goal})
    await _enqueue(session, run, "run.created", {"run_id": str(run.id)})
    await session.commit()
    await session.refresh(run)
    return run


async def get_run(session: AsyncSession, *, org_id: uuid.UUID, run_id: uuid.UUID) -> Run | None:
    result = await session.execute(select(Run).where(Run.id == run_id, Run.org_id == org_id))
    return result.scalar_one_or_none()


async def list_runs(session: AsyncSession, *, org_id: uuid.UUID, limit: int = 50) -> list[Run]:
    result = await session.execute(
        select(Run).where(Run.org_id == org_id).order_by(Run.created_at.desc()).limit(limit)
    )
    return list(result.scalars().all())


async def transition_run(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    run_id: uuid.UUID,
    target: RunStatus,
    reason: str | None = None,
    expected_version: int | None = None,
) -> Run:
    run = await get_run(session, org_id=org_id, run_id=run_id)
    if run is None:
        raise RunNotFoundError(run_id)
    if expected_version is not None and run.version != expected_version:
        raise VersionConflictError(run_id, expected=expected_version, actual=run.version)
    previous_status = run.status
    assert_transition(previous_status, target)
    run.status = target.value
    run.version += 1
    await _append_event(
        session,
        run,
        f"run.{target.value}",
        {"from": previous_status, "to": target.value, "reason": reason},
    )
    await _enqueue(
        session,
        run,
        "run.status_changed",
        {"run_id": str(run.id), "status": target.value, "version": run.version},
    )
    await session.commit()
    await session.refresh(run)
    return run


async def execute_sandbox(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    run_id: uuid.UUID,
    code: str,
    test_code: str | None = None,
    timeout: int = 20,
    network_isolated: bool = True,
) -> ExecutionResult:
    """Execute code (optionally with tests) in the sandbox and record evidence."""
    run = await get_run(session, org_id=org_id, run_id=run_id)
    if run is None:
        raise RunNotFoundError(run_id)

    if can_transition(run.status, RunStatus.RUNNING):
        run = await transition_run(
            session,
            org_id=org_id,
            run_id=run_id,
            target=RunStatus.RUNNING,
            reason="sandbox_execution_started",
        )

    if test_code and test_code.strip():
        result = execute_with_tests(code=code, test_code=test_code, timeout=timeout, network_isolated=network_isolated)
    else:
        result = execute_code(code=code, timeout=timeout, network_isolated=network_isolated)
    metrics.inc("sandbox_executions_total", backend=result.backend, outcome="ok" if result.exit_code == 0 else "failed")

    symptom = extract_symptom(result)
    verdict: VerificationVerdict = determine_verdict(result, extract_symptom_flag=True)

    # Persist the execution evidence as an append-only artifact.
    execution_content = {
        "code": code,
        "test_code": test_code or "",
        **result.to_dict(),
        "verdict": verdict.verdict.value,
        "verdict_reason": verdict.reason,
        "severity": verdict.severity,
        "symptom_category": symptom.error_type if symptom else None,
    }
    session.add(
        RunArtifact(
            org_id=org_id,
            run_id=run_id,
            kind="execution",
            content=json.dumps(execution_content, sort_keys=True, default=str),
        )
    )
    await _append_event(
        session,
        run,
        f"verdict.{verdict.verdict.value}",
        {
            "verdict": verdict.verdict.value,
            "reason": verdict.reason,
            "severity": verdict.severity,
            "symptom_category": symptom.error_type if symptom else None,
            "exit_code": result.exit_code,
            "tests_run": result.tests_run,
            "tests_passed": result.tests_passed,
            "tests_failed": result.tests_failed,
            "backend": result.backend,
            "auto_transition": verdict.auto_transition,
        },
    )
    await session.flush()

    target: RunStatus | None = None
    if verdict.verdict == Verdict.TIMEOUT:
        target = RunStatus.FAILED
    elif verdict.verdict == Verdict.PASSED:
        target = RunStatus.SUCCEEDED
    elif verdict.verdict in (Verdict.FAILED, Verdict.ERROR, Verdict.AMBIGUOUS):
        target = RunStatus.FAILED

    if target is not None and can_transition(run.status, target):
        run = await transition_run(
            session,
            org_id=org_id,
            run_id=run_id,
            target=target,
            reason=f"verdict_{verdict.verdict.value}",
        )
    else:
        # Keep a verified stage on an already-succeeded run when the user
        # re-runs edited code; the execution panel still shows the new evidence.
        if not (
            (run.current_stage or "").startswith("verification:")
            and run.status == RunStatus.SUCCEEDED.value
        ):
            run.current_stage = f"executed:{verdict.verdict.value}"
        await session.commit()

    return result


class RunNotFoundError(LookupError):
    def __init__(self, run_id: uuid.UUID) -> None:
        self.run_id = run_id
        super().__init__(f"run {run_id} not found")


class VersionConflictError(RuntimeError):
    def __init__(self, run_id: uuid.UUID, *, expected: int, actual: int) -> None:
        self.run_id = run_id
        self.expected = expected
        self.actual = actual
        super().__init__(f"run {run_id} version conflict: expected {expected}, got {actual}")


async def _append_event(
    session: AsyncSession,
    run: Run,
    event_type: str,
    payload: dict[str, object],
) -> None:
    session.add(
        RunEvent(
            org_id=run.org_id,
            run_id=run.id,
            event_type=event_type,
            payload=json.dumps(payload, sort_keys=True, default=str),
        )
    )


async def _enqueue(
    session: AsyncSession,
    run: Run,
    topic: str,
    payload: dict[str, object],
) -> None:
    session.add(
        OutboxMessage(
            org_id=run.org_id,
            topic=topic,
            payload=json.dumps(payload, sort_keys=True),
        )
    )
