from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, List

if TYPE_CHECKING:
    from codepilot_ai.sandbox_runner.execution import ExecutionResult


@dataclass(frozen=True, slots=True)
class Symptom:
    """Extracted symptom from a test failure execution result."""

    error_type: str
    error_message: str
    patterns: List[str] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    timed_out: bool = False

    # Derived flags
    is_syntax_error: bool = False
    is_assertion_error: bool = False
    is_import_error: bool = False
    is_name_error: bool = False
    is_type_error: bool = False
    is_zero_division: bool = False
    is_keyboard_interrupt: bool = False


def extract_symptom(result: "ExecutionResult") -> Symptom:
    """Extract structured symptom from an ExecutionResult.

    Parses stdout/stderr to identify error types and messages,
    matching common Python exception patterns.
    """
    combined = result.stderr + "\n" + result.stdout

    error_type = _determine_error_type(combined)
    error_message = _extract_error_message(combined, error_type)
    patterns = _extract_patterns(combined)

    return Symptom(
        error_type=error_type,
        error_message=error_message,
        patterns=patterns,
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
        timed_out=result.timed_out,
        is_syntax_error=_is_syntax_error(combined),
        is_assertion_error=_is_assertion_error(combined),
        is_import_error=_is_import_error(combined),
        is_name_error=_is_name_error(combined),
        is_type_error=_is_type_error(combined),
        is_zero_division=_is_zero_division(combined),
        is_keyboard_interrupt=_is_keyboard_interrupt(combined),
    )


def _determine_error_type(text: str) -> str:
    """Determine the primary error type from the output text."""
    lower = text.lower()

    # Timeout check first
    if "timed out" in lower or "timeout" in lower:
        return "timeout"

    # SyntaxError - check before generic patterns
    if ("syntaxerror" in lower or "compilation error" in lower
            or "invalid syntax" in lower or "syntax error" in lower):
        return "SyntaxError"

    # AssertionError
    if "assertionerror" in lower:
        return "AssertionError"

    # ImportError / ModuleNotFoundError
    if "importerror" in lower or "modulenotfounderror" in lower:
        return "ImportError"

    # NameError
    if "nameerror" in lower:
        return "NameError"

    # TypeError
    if "typeerror" in lower:
        return "TypeError"

    # ZeroDivisionError
    if "zerodivisionerror" in lower or "division by zero" in lower:
        return "ZeroDivisionError"

    # KeyboardInterrupt
    if "keyboardinterrupt" in lower:
        return "KeyboardInterrupt"

    # Generic error - check for "error:" pattern which indicates a real error message
    if "error:" in lower:
        return "RuntimeError"

    # Check for generic "error" substring but exclude known error types
    if "error" in lower:
        return "Unknown"

    return "Unknown"


def _extract_error_message(text: str, error_type: str) -> str:
    """Extract the error message for the given error type."""
    # Use the last line of stderr/stdout as the error message
    lines = text.strip().split("\n")
    # Filter out empty lines and common prefixes
    meaningful_lines = [
        line.strip() for line in lines if line.strip() and not line.strip().startswith("warning:")
    ]

    if not meaningful_lines:
        return ""

    # For known error types, try to find the relevant message
    if error_type == "SyntaxError":
        # Syntax error messages often appear in stderr or last output line
        for line in reversed(meaningful_lines):
            if "syntax" in line.lower() or "invalid" in line.lower():
                return line
        return meaningful_lines[-1]

    if error_type == "AssertionError":
        for line in reversed(meaningful_lines):
            if "assert" in line.lower():
                return line
        return meaningful_lines[-1]

    if error_type in ("ImportError", "NameError", "TypeError", "ZeroDivisionError"):
        # These typically have "message: ..." format
        for line in reversed(meaningful_lines):
            if error_type.lower() in line.lower():
                return line
        return meaningful_lines[-1]

    # Default: return last meaningful line
    return meaningful_lines[-1]


def _extract_patterns(text: str) -> List[str]:
    """Extract useful patterns from the output text."""
    patterns = []
    lower = text.lower()

    # Look for file/line references
    file_patterns = re.findall(r"[']?([a-zA-Z0-9_/.-]+\.py)[']?\s*:\s*(\d+)", text)
    for match in file_patterns:
        patterns.append(f"file:{match[0]}:line:{match[1]}")

    # Look for assertion patterns
    if "assert" in lower:
        patterns.append("assertion")

    # Look for import patterns
    if re.search(r"import\s+\w+", lower):
        patterns.append("import")

    # Look for division patterns
    if "/ " in lower or "div" in lower:
        patterns.append("division")

    # Look for loop/iteration patterns
    if "for " in lower:
        patterns.append("loop")

    # Look for comparison patterns
    if "==" in lower or "!=" in lower:
        patterns.append("comparison")

    return list(set(patterns))


def _is_syntax_error(text: str) -> bool:
    return ("syntaxerror" in text.lower() or
            "compilation error" in text.lower() or
            "invalid syntax" in text.lower() or
            "syntax error" in text.lower())


def _is_assertion_error(text: str) -> bool:
    return "assertionerror" in text.lower()


def _is_import_error(text: str) -> bool:
    return "importerror" in text.lower() or "modulenotfounderror" in text.lower()


def _is_name_error(text: str) -> bool:
    return "nameerror" in text.lower()


def _is_type_error(text: str) -> bool:
    return "typeerror" in text.lower()


def _is_zero_division(text: str) -> bool:
    return "zerodivisionerror" in text.lower() or "division by zero" in text.lower()


def _is_keyboard_interrupt(text: str) -> bool:
    return "keyboardinterrupt" in text.lower()