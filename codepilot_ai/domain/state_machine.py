"""Run state machine.

This is the canonical lifecycle for a run. Only this module may decide valid
status transitions. DB updates must be paired with a run_events row in the same
transaction (enforced by service layer / DB trigger later).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class RunStatus(Enum):
    """Run status enum with string values."""

    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES: frozenset[RunStatus] = frozenset(
    {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}
)

# Allowed transitions: current -> set of next states.
_TRANSITIONS: dict[RunStatus, set[RunStatus]] = {
    RunStatus.QUEUED: {RunStatus.RUNNING, RunStatus.CANCELLED, RunStatus.FAILED},
    RunStatus.RUNNING: {
        RunStatus.AWAITING_APPROVAL,
        RunStatus.SUCCEEDED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    },
    RunStatus.AWAITING_APPROVAL: {RunStatus.RUNNING, RunStatus.CANCELLED, RunStatus.FAILED},
    RunStatus.SUCCEEDED: set(),
    # A failed reproduction run can be reopened when a verified patch is applied.
    RunStatus.FAILED: {RunStatus.RUNNING},
    RunStatus.CANCELLED: set(),
}


class InvalidTransitionError(ValueError):
    def __init__(self, current: RunStatus, target: RunStatus) -> None:
        self.current = current
        self.target = target
        super().__init__(f"invalid run transition: {current} -> {target}")


def can_transition(current: RunStatus | str, target: RunStatus | str) -> bool:
    if isinstance(current, str):
        current = RunStatus(current)
    if isinstance(target, str):
        target = RunStatus(target)
    return target in _TRANSITIONS[current]


def assert_transition(current: RunStatus | str, target: RunStatus | str) -> None:
    if isinstance(current, str):
        current = RunStatus(current)
    if isinstance(target, str):
        target = RunStatus(target)
    if not can_transition(current, target):
        raise InvalidTransitionError(current, target)


@dataclass(frozen=True, slots=True)
class Transition:
    from_status: RunStatus
    to_status: RunStatus
    reason: str | None = None