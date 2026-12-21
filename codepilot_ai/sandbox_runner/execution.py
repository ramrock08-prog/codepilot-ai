from __future__ import annotations

import subprocess
import json
import tempfile
import os
import sys
import signal
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from codepilot_ai.domain.symptom_extraction import extract_symptom, Symptom

SANDBOX_TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 1024 * 1024  # 1MB
DEFAULT_DOCKER_IMAGE = "python:3.12-slim"


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    exit_code: int
    stdout: str
    stderr: str
    execution_time: float
    timed_out: bool
    resources: Dict[str, Any] = field(default_factory=dict)
    symptoms: List[Symptom] = field(default_factory=list)


def _build_docker_command(
    code: str,
    image: str = DEFAULT_DOCKER_IMAGE,
    timeout: int = SANDBOX_TIMEOUT_SECONDS,
    network_isolated: bool = True,
    memory: str = "256m",
    cpu_limit: str = "0.5",
    pids_limit: int = 64,
    workdir: str = "/tmp/sandbox",
) -> List[str]:
    """Build a docker run command for isolated execution.

    Uses single-quoted -c to avoid bash interpretation of parentheses.
    Single quotes inside code are doubled for bash compatibility.
    """
    # Escape single quotes in code for bash single-quote compatibility
    # Bash single quotes don't allow escaping inside, so we double them
    escaped_code = code.replace("'", "''")
    shell_code = f"'{escaped_code}'"

    cmd = [
        "wsl", "docker", "run", "--rm",
    ]

    if network_isolated:
        cmd.extend(["--network=none"])

    cmd.extend([
        f"--pids-limit={pids_limit}",
        f"--memory={memory}",
        f"--cpus={cpu_limit}",
        f"-w={workdir}",
        image,
        "python",
        "-c",
        shell_code,
    ])

    return cmd


def _sanitize_code(code: str) -> str:
    """Remove dangerous imports and patterns from user code."""
    dangerous_imports = {"os", "subprocess", "socket", "http", "ftplib", "smtplib", "multiprocessing", "concurrent"}
    lines = code.split("\n")
    safe_lines = []
    for line in lines:
        stripped = line.strip()
        is_dangerous = False
        for dangerous in dangerous_imports:
            if stripped.startswith(f"import {dangerous}") or stripped.startswith(f"from {dangerous}"):
                is_dangerous = True
                break
        if is_dangerous:
            safe_lines.append("# blocked: dangerous import")
            continue
        safe_lines.append(line)
    return "\n".join(safe_lines)


def execute_code(
    code: str,
    timeout: Optional[int] = None,
    network_isolated: bool = True,
    memory: str = "256m",
    cpu_limit: str = "0.5",
    pids_limit: int = 64,
    workdir: str = "/tmp/sandbox",
    image: str = DEFAULT_DOCKER_IMAGE,
) -> ExecutionResult:
    """Execute Python code in an isolated sandbox using Docker.

    Args:
        code: Python code to execute
        timeout: Seconds before timeout (default: 30)
        network_isolated: Whether to isolate network access
        memory: Memory limit (e.g., "256m")
        cpu_limit: CPU limit (e.g., "0.5")
        pids_limit: PID limit
        workdir: Working directory inside sandbox
        image: Docker image to use

    Returns:
        ExecutionResult with exit code, stdout, stderr, timing info, and symptoms
    """
    code = _sanitize_code(code)
    docker_cmd = _build_docker_command(
        code, image, timeout, network_isolated, memory, cpu_limit, pids_limit, workdir
    )

    start_time = time.time()

    try:
        result = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=timeout + 5 if timeout else SANDBOX_TIMEOUT_SECONDS + 5,
        )

        execution_time = time.time() - start_time

        # Extract structured symptom from the execution result
        symptom = extract_symptom(result)

        return ExecutionResult(
            exit_code=result.returncode,
            stdout=result.stdout[-MAX_OUTPUT_BYTES:] if result.stdout else "",
            stderr=result.stderr[-MAX_OUTPUT_BYTES:] if result.stderr else "",
            execution_time=execution_time,
            timed_out=False,
            symptoms=[symptom],
        )

    except subprocess.TimeoutExpired:
        execution_time = time.time() - start_time
        return ExecutionResult(
            exit_code=-1,
            stdout="",
            stderr=f"Execution timed out after {timeout}s",
            execution_time=execution_time,
            timed_out=True,
            symptoms=[],
        )
    except Exception as e:
        execution_time = time.time() - start_time
        return ExecutionResult(
            exit_code=-2,
            stdout="",
            stderr=f"Sandbox error: {str(e)}",
            execution_time=execution_time,
            timed_out=False,
            symptoms=[],
        )


def execute_with_tests(
    code: str,
    test_code: str,
    timeout: Optional[int] = None,
    **sandbox_kwargs,
) -> ExecutionResult:
    """Execute code with embedded tests and report pass/fail.

    Args:
        code: Python module code
        test_code: Test functions using pytest
        timeout: Seconds before timeout
        **sandbox_kwargs: Additional arguments for execute_code

    Returns:
        ExecutionResult with test outcomes included in symptoms
    """
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as tf:
        tf.write(test_code)
        test_file = tf.name

    try:
        # Execute the module with tests
        result = execute_code(
            f"import sys\nsys.path.insert(0, '{tempfile.gettempdir()}')\nimport {__import__('os').path.basename(test_file).split('.')[0]}"
        , **sandbox_kwargs)

        # Also run the tests directly
        test_result = subprocess.run(
            ["python", "-m", "pytest", test_file, "-v", "--tb=short"],
            capture_output=True,
            text=True,
            timeout=(timeout or SANDBOX_TIMEOUT_SECONDS) + 5,
        )

        # Combine symptoms - use the test result's stderr for additional symptoms
        combined_stderr = result.stderr + test_result.stderr

        # Extract symptom from the combined result
        combined_symptom = extract_symptom_type(
            exit_code=test_result.returncode,
            stderr=combined_stderr,
            execution_time=max(result.execution_time, test_result.__dict__.get("execution_time", 0) if hasattr(test_result, "__dict__") else 0)
        )

        return ExecutionResult(
            exit_code=test_result.returncode,
            stdout=result.stdout,
            stderr=combined_stderr,
            execution_time=max(result.execution_time, test_result.__dict__.get("execution_time", 0) if hasattr(test_result, "__dict__") else 0),
            timed_out=getattr(test_result, "timed_out", False) if hasattr(test_result, "timed_out") else False,
            symptoms=[combined_symptom],
        )
    finally:
        os.unlink(test_file)


def extract_symptom_type(exit_code: int, stderr: str, execution_time: float) -> Symptom:
    """Extract a symptom type from execution output.
    
    This is a simplified extraction for use in execute_with_tests.
    """
    import re
    combined = stderr
    
    # Determine error type
    lower = combined.lower()
    
    if execution_time >= SANDBOX_TIMEOUT_SECONDS * 0.8:
        return Symptom(
            error_type="timeout",
            error_message="Execution timed out",
            patterns=[],
            stdout="",
            stderr=stderr,
            exit_code=exit_code,
            timed_out=True,
            is_syntax_error=False,
            is_assertion_error=False,
            is_import_error=False,
            is_name_error=False,
            is_type_error=False,
            is_zero_division=False,
            is_keyboard_interrupt=False,
        )
    
    if "syntaxerror" in lower or "invalid syntax" in lower or "unterminated string" in lower:
        return Symptom(
            error_type="syntax_error",
            error_message="Syntax error in executed code",
            patterns=[],
            stdout="",
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            is_syntax_error=True,
            is_assertion_error=False,
            is_import_error=False,
            is_name_error=False,
            is_type_error=False,
            is_zero_division=False,
            is_keyboard_interrupt=False,
        )
    
    if "assertionerror" in lower or "assert" in lower:
        return Symptom(
            error_type="assertion_error",
            error_message="Assertion error in executed code",
            patterns=[],
            stdout="",
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            is_syntax_error=False,
            is_assertion_error=True,
            is_import_error=False,
            is_name_error=False,
            is_type_error=False,
            is_zero_division=False,
            is_keyboard_interrupt=False,
        )
    
    if "importerror" in lower or "blocked" in lower:
        return Symptom(
            error_type="import_error",
            error_message="Import error or blocked import",
            patterns=[],
            stdout="",
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            is_syntax_error=False,
            is_assertion_error=False,
            is_import_error=True,
            is_name_error=False,
            is_type_error=False,
            is_zero_division=False,
            is_keyboard_interrupt=False,
        )
    
    if "nameerror" in lower:
        return Symptom(
            error_type="name_error",
            error_message="Name error in executed code",
            patterns=[],
            stdout="",
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            is_syntax_error=False,
            is_assertion_error=False,
            is_import_error=False,
            is_name_error=True,
            is_type_error=False,
            is_zero_division=False,
            is_keyboard_interrupt=False,
        )
    
    if "typeerror" in lower:
        return Symptom(
            error_type="type_error",
            error_message="Type error in executed code",
            patterns=[],
            stdout="",
            stderr=stderr,
            exit_code=exit_code,
            timed_out=False,
            is_syntax_error=False,
            is_assertion_error=False,
            is_import_error=False,
            is_name_error=False,
            is_type_error=True,
            is_zero_division=False,
            is_keyboard_interrupt=False,
        )
    
    # Default: generic failure
    return Symptom(
        error_type="runtime_error",
        error_message="Runtime error in executed code",
        patterns=[],
        stdout="",
        stderr=stderr,
        exit_code=exit_code,
        timed_out=False,
        is_syntax_error=False,
        is_assertion_error=False,
        is_import_error=False,
        is_name_error=False,
        is_type_error=False,
        is_zero_division=False,
        is_keyboard_interrupt=False,
    )


# Convenience functions for common patterns
def hello_world() -> ExecutionResult:
    """Simple hello world execution for testing."""
    return execute_code('print("Hello, World!")')


def simple_assert() -> ExecutionResult:
    """Test basic assertion execution."""
    return execute_code('x = 1 + 1\nassert x == 2\nprint("Assertion passed")')


def failing_assert() -> ExecutionResult:
    """Test failing assertion."""
    return execute_code('x = 1 + 1\nassert x == 3\n')


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Sandbox execution tester")
    parser.add_argument("code", help="Python code to execute")
    args = parser.parse_args()

    result = execute_code(args.code)
    print(f"Exit code: {result.exit_code}")
    print(f"Stdout: {result.stdout}")
    print(f"Stderr: {result.stderr}")
    print(f"Timed out: {result.timed_out}")
    print(f"Execution time: {result.execution_time:.2f}s")
    print(f"Symptoms: {len(result.symptoms)}")
    for s in result.symptoms:
        print(f"  - {s.error_type}: {s.error_message}")