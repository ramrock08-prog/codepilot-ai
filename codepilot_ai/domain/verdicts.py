from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional

from codepilot_ai.domain.symptom_extraction import extract_symptom, Symptom
from codepilot_ai.domain.patch_execution import PatchResult


class Verdict(Enum):
    """Verdict of code execution/test execution."""

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    TIMEOUT = "timeout"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class VerificationVerdict:
    """Structured verdict from code verification."""

    verdict: Verdict
    reason: str
    symptom: Optional[Symptom] = None
    severity: str = "medium"  # low, medium, high, critical
    auto_transition: bool = True  # Whether the state machine can auto-transition
    target_status: str | None = None  # Target status if auto-transitioning


def determine_verdict(
    result: "ExecutionResult",
    *,
    extract_symptom_flag: bool = True,
) -> VerificationVerdict:
    """Determine the verification verdict from an ExecutionResult.

    Args:
        result: The ExecutionResult from sandbox execution
        extract_symptom_flag: Whether to extract structured symptom from the result

    Returns:
        VerificationVerdict with the determined verdict and reason
    """
    symptom = None
    if extract_symptom_flag:
        symptom = extract_symptom(result)

    # Check for timeout first
    if result.timed_out:
        return VerificationVerdict(
            verdict=Verdict.TIMEOUT,
            reason=f"Execution timed out after {result.execution_time:.1f}s",
            symptom=symptom,
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    # Check exit code
    if result.exit_code != 0:
        return _verdict_from_exit_code(result, symptom)

    # Success - no errors
    return VerificationVerdict(
        verdict=Verdict.PASSED,
        reason="Code executed successfully with exit code 0",
        symptom=symptom,
        severity="low",
        auto_transition=True,
        target_status="succeeded",
    )


def _verdict_from_exit_code(
    result: "ExecutionResult", symptom: Optional[Symptom]
) -> VerificationVerdict:
    """Determine verdict based on non-zero exit code."""
    error_type = symptom.error_type if symptom else "unknown"
    error_message = symptom.error_message if symptom else result.stderr or result.stdout or "unknown error"

    # Map error types to verdicts
    if symptom.is_syntax_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Syntax error: {error_message}",
            symptom=symptom,
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_assertion_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Assertion error: {error_message}",
            symptom=symptom,
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_import_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Import error: {error_message}",
            symptom=symptom,
            severity="medium",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_name_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Name error: {error_message}",
            symptom=symptom,
            severity="medium",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_type_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Type error: {error_message}",
            symptom=symptom,
            severity="medium",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_zero_division:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Zero division error: {error_message}",
            symptom=symptom,
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_keyboard_interrupt:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Keyboard interrupt: {error_message}",
            symptom=symptom,
            severity="medium",
            auto_transition=False,
            target_status="failed",
        )

    # Generic runtime error from non-zero exit code
    return VerificationVerdict(
        verdict=Verdict.FAILED,
        reason=f"Runtime error (exit code {result.exit_code}): {error_message[:200]}",
        symptom=symptom,
        severity="medium",
        auto_transition=True,
        target_status="failed",
    )


def determine_verdict_from_symptom(
    symptom: Symptom,
    *,
    exit_code: int,
    execution_time: float,
) -> VerificationVerdict:
    """Determine verdict from a pre-extracted symptom.

    Useful when you already have a symptom and want to determine
    the verdict without re-processing the execution result.
    """
    # Check timeout
    if exit_code == -1 or execution_time > 30:
        return VerificationVerdict(
            verdict=Verdict.TIMEOUT,
            reason=f"Execution timed out after {execution_time:.1f}s",
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    # Check based on error type
    if symptom.is_syntax_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Syntax error: {symptom.error_message}",
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_assertion_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Assertion error: {symptom.error_message}",
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_import_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Import error: {symptom.error_message}",
            severity="medium",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_name_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Name error: {symptom.error_message}",
            severity="medium",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_type_error:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Type error: {symptom.error_message}",
            severity="medium",
            auto_transition=True,
            target_status="failed",
        )

    if symptom.is_zero_division:
        return VerificationVerdict(
            verdict=Verdict.FAILED,
            reason=f"Zero division error: {symptom.error_message}",
            severity="high",
            auto_transition=True,
            target_status="failed",
        )

    # Generic failure
    return VerificationVerdict(
        verdict=Verdict.FAILED,
        reason=f"Execution failed: {symptom.error_type}: {symptom.error_message}",
        severity="medium",
        auto_transition=True,
        target_status="failed",
    )