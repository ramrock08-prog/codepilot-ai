from __future__ import annotations

import json
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from codepilot_ai.domain.state_machine import RunStatus, assert_transition
from codepilot_ai.infrastructure.models import OutboxMessage, Run, RunEvent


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
