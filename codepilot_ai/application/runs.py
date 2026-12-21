from __future__ import annotations

import json
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.domain.verdicts import VerificationVerdict, determine_verdict, Verdict
from codepilot_ai.domain.symptom_extraction import Symptom, extract_symptom
from codepilot_ai.domain.patch_execution import apply_patch, PatchResult
from codepilot_ai.domain.state_machine import RunStatus, assert_transition
from codepilot_ai.infrastructure.models import OutboxMessage, Run
from codepilot_ai.sandbox_runner.execution import execute_code, ExecutionResult


async def create_run(
    session: AsyncSession,
    *,
    org_id: uuid.UUID,
    project_id: uuid.UUID,
    goal: str,
) -> Run:
    run = Run(org_id=org_id, project_id=project_id, goal=goal, status=RunStatus.QUEUED.value)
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
    session: Any,
    *,
    org_id: uuid.UUID,
    run_id: uuid.UUID,
    code: str,
    timeout: int = 30,
    network_isolated: bool = True,
) -> ExecutionResult:
    """Execute code in a sandbox and update run status.

    Args:
        session: DB session
        org_id: Organisation ID
        run_id: Run ID
        code: Python code to execute
        timeout: Seconds before timeout
        network_isolated: Whether to isolate network access

    Returns:
        ExecutionResult with results
    """
    from codepilot_ai.infrastructure.models import Run

    run = await get_run(session, org_id=org_id, run_id=run_id)
    if run is None:
        raise RunNotFoundError(run_id)

    # Transition to running if not already
    if run.status != RunStatus.RUNNING.value:
        await transition_run(
            session,
            org_id=org_id,
            run_id=run_id,
            target=RunStatus.RUNNING,
            reason="sandbox_execution_started",
        )

    # Execute code in sandbox
    result = execute_code(
        code=code,
        timeout=timeout,
        network_isolated=network_isolated,
    )

    # Extract structured symptom using new domain module
    symptom = extract_symptom(result)

    # Determine verification verdict using new verdict module
    verdict: VerificationVerdict = determine_verdict(result, extract_symptom_flag=True)

    # Record verdict as run event
    await _append_event(
        session,
        run,
        f"verdict.{verdict.verdict.value}",
        {
            "verdict": verdict.verdict.value,
            "reason": verdict.reason,
            "severity": verdict.severity,
            "symptom_category": symptom.error_type if symptom else None,
            "auto_transition": verdict.auto_transition,
        },
    )

    # Determine final status based on verdict
    if verdict.verdict == Verdict.TIMEOUT:
        await transition_run(
            session,
            org_id=org_id,
            run_id=run_id,
            target=RunStatus.FAILED,
            reason="sandbox_timed_out",
        )
    elif verdict.verdict == Verdict.FAILED:
        await transition_run(
            session,
            org_id=org_id,
            run_id=run_id,
            target=RunStatus.FAILED,
            reason=f"verdict_{verdict.verdict.value}",
        )
    elif verdict.verdict == Verdict.PASSED:
        await transition_run(
            session,
            org_id=org_id,
            run_id=run_id,
            target=RunStatus.SUCCEEDED,
            reason="sandbox_execution_success",
        )
    else:
        # AMBIGUOUS or ERROR - transition to failed
        await transition_run(
            session,
            org_id=org_id,
            run_id=run_id,
            target=RunStatus.FAILED,
            reason=f"verdict_{verdict.verdict.value}",
        )

    # Attach verdict to result for API response
    result._verdict = verdict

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
            payload=json.dumps(payload, sort_keys=True),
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
