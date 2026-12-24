import pytest

from codepilot_ai.domain.state_machine import (
    InvalidTransitionError,
    RunStatus,
    assert_transition,
    can_transition,
)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (RunStatus.QUEUED, RunStatus.RUNNING),
        (RunStatus.RUNNING, RunStatus.AWAITING_APPROVAL),
        (RunStatus.AWAITING_APPROVAL, RunStatus.RUNNING),
        (RunStatus.RUNNING, RunStatus.SUCCEEDED),
        (RunStatus.QUEUED, RunStatus.CANCELLED),
        (RunStatus.FAILED, RunStatus.RUNNING),
    ],
)
def test_valid_transitions(current: RunStatus, target: RunStatus) -> None:
    assert can_transition(current, target)
    assert_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (RunStatus.SUCCEEDED, RunStatus.RUNNING),
        (RunStatus.QUEUED, RunStatus.SUCCEEDED),
        (RunStatus.RUNNING, RunStatus.QUEUED),
    ],
)
def test_invalid_transitions(current: RunStatus, target: RunStatus) -> None:
    assert not can_transition(current, target)
    with pytest.raises(InvalidTransitionError):
        assert_transition(current, target)
