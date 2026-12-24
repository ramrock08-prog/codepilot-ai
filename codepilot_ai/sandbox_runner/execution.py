"""Sandbox runner: execute untrusted Python in an isolated container.

Tier 0 = hardened Docker (runc) for local development.
Tier 1 = the same hardened container run with ``--runtime=runsc`` (gVisor) on a
          dedicated Linux host. No silent downgrade: if runsc is unavailable the
          job fails with ``sandbox_unavailable``.
A remote Wandbox backend is available for public demo deployments where the web
container has no Docker daemon; it is labelled honestly in every result.
"""

from __future__ import annotations

import base64
import json
import platform
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from codepilot_ai.config import Settings
from codepilot_ai.config import settings as default_settings
from codepilot_ai.domain.symptom_extraction import Symptom, extract_symptom

SANDBOX_TIMEOUT_SECONDS = 20
MAX_OUTPUT_BYTES = 1024 * 1024  # 1 MiB
DEFAULT_DOCKER_IMAGE = "python:3.12-slim"
TEST_RESULTS_MARKER = "__CODEPILOT_TEST_RESULTS__="

_BLOCKED_IMPORTS = frozenset(
    {"os", "subprocess", "socket", "http", "ftplib", "smtplib", "multiprocessing", "concurrent"}
)


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    exit_code: int
    stdout: str
    stderr: str
    execution_time: float
    timed_out: bool
    resources: dict[str, Any] = field(default_factory=dict)
    symptoms: list[Symptom] = field(default_factory=list)
    tests_run: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    test_failures: tuple[str, ...] = ()
    backend: str = "docker"
    sandbox_available: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "execution_time": self.execution_time,
            "timed_out": self.timed_out,
            "resources": self.resources,
            "symptoms": [
                {
                    "error_type": s.error_type,
                    "error_message": s.error_message,
                    "patterns": s.patterns,
                    "is_syntax_error": s.is_syntax_error,
                    "is_assertion_error": s.is_assertion_error,
                    "is_import_error": s.is_import_error,
                    "is_name_error": s.is_name_error,
                    "is_type_error": s.is_type_error,
                    "is_zero_division": s.is_zero_division,
                }
                for s in self.symptoms
            ],
            "tests_run": self.tests_run,
            "tests_passed": self.tests_passed,
            "tests_failed": self.tests_failed,
            "test_failures": list(self.test_failures),
            "backend": self.backend,
            "sandbox_available": self.sandbox_available,
        }


def _sanitize_code(code: str) -> str:
    """Defense-in-depth static import block (isolation is enforced by Docker)."""
    lines = []
    for line in code.split("\n"):
        stripped = line.strip()
        blocked = False
        for dangerous in _BLOCKED_IMPORTS:
            if stripped.startswith(f"import {dangerous}") or stripped.startswith(f"from {dangerous}"):
                blocked = True
                break
        if blocked:
            lines.append("# blocked: dangerous import")
        else:
            lines.append(line)
    return "\n".join(lines)


def _docker_prefix(cfg: Settings) -> list[str]:
    docker = shutil.which("docker")
    if platform.system() == "Windows" and not docker:
        wsl = shutil.which("wsl")
        if wsl:
            return ["wsl", "-d", cfg.sandbox_wsl_distro, "--", "docker"]
    return ["docker"]


def build_docker_command(
    *,
    timeout: int,
    network_isolated: bool = True,
    cfg: Settings | None = None,
    container_name: str | None = None,
) -> list[str]:
    """Return the hardened ``docker run`` argv used for one sandboxed job."""
    config = cfg or default_settings
    name = container_name or f"codepilot-sbx-{uuid.uuid4().hex[:12]}"
    cmd = _docker_prefix(config) + [
        "run",
        "--rm",
        "-i",
        "--name",
        name,
        "--read-only",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=16m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        f"--pids-limit={config.sandbox_pids_limit}",
        f"--memory={config.sandbox_memory}",
        f"--memory-swap={config.sandbox_memory}",
        f"--cpus={config.sandbox_cpus}",
        "--user",
        "65534:65534",
        "-w",
        "/tmp",
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "HOME=/tmp",
        "--env",
        "PYTHONUNBUFFERED=1",
    ]
    if network_isolated:
        cmd.append("--network=none")
    runtime = (config.sandbox_runtime or "").strip()
    if runtime:
        cmd.extend(["--runtime", runtime])
    cmd.extend([config.sandbox_image, "python", "-"])
    return cmd


def sandbox_info(cfg: Settings | None = None) -> dict[str, Any]:
    config = cfg or default_settings
    runtime = (config.sandbox_runtime or "").strip()
    backend = (config.sandbox_backend or "docker").strip().lower()
    return {
        "backend": backend,
        "tier": "tier1-gvisor" if backend == "docker" and runtime else ("tier0-docker" if backend == "docker" else f"remote-{backend}"),
        "runtime": runtime or ("runc" if backend == "docker" else backend),
        "image": config.sandbox_image if backend == "docker" else "",
        "network": "none" if backend == "docker" else "remote",
        "limits": {
            "memory": config.sandbox_memory,
            "cpus": config.sandbox_cpus,
            "pids": config.sandbox_pids_limit,
            "timeout_seconds": SANDBOX_TIMEOUT_SECONDS,
        },
    }


def _symptom_for(
    exit_code: int, stdout: str, stderr: str, timed_out: bool, execution_time: float
) -> list[Symptom]:
    stub = ExecutionResult(
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        execution_time=execution_time,
        timed_out=timed_out,
    )
    return [extract_symptom(stub)]


def _unavailable(message: str, started: float, backend: str) -> ExecutionResult:
    elapsed = time.time() - started
    stderr = f"sandbox_unavailable: {message}"
    return ExecutionResult(
        exit_code=-2,
        stdout="",
        stderr=stderr,
        execution_time=elapsed,
        timed_out=False,
        symptoms=_symptom_for(-2, "", stderr, False, elapsed),
        backend=backend,
        sandbox_available=False,
    )


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[-limit:]


def _parse_test_results(stdout: str) -> tuple[str, list[dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    kept_lines: list[str] = []
    for line in stdout.splitlines():
        if line.startswith(TEST_RESULTS_MARKER):
            try:
                parsed = json.loads(line[len(TEST_RESULTS_MARKER) :])
                if isinstance(parsed, list):
                    results = [item for item in parsed if isinstance(item, dict)]
            except json.JSONDecodeError:
                pass
            continue
        kept_lines.append(line)
    return "\n".join(kept_lines), results


def _compose_test_script(code: str, test_code: str) -> str:
    payload = base64.b64encode(
        json.dumps({"code": _sanitize_code(code), "tests": test_code}).encode("utf-8")
    ).decode("ascii")
    return (
        "import base64, json, sys, traceback, types\n"
        f'payload = json.loads(base64.b64decode("{payload}").decode("utf-8"))\n'
        'mod = types.ModuleType("solution")\n'
        "mod.__dict__[\"__builtins__\"] = __builtins__\n"
        'sys.modules["solution"] = mod\n'
        "try:\n"
        '    exec(compile(payload["code"], "solution.py", "exec"), mod.__dict__)\n'
        "except BaseException:\n"
        "    traceback.print_exc()\n"
        "    sys.exit(1)\n"
        "namespace = dict(mod.__dict__)\n"
        'namespace["solution"] = mod\n'
        'namespace["module"] = mod\n'
        'namespace["__name__"] = "test_solution"\n'
        "try:\n"
        '    exec(compile(payload["tests"], "test_solution.py", "exec"), namespace)\n'
        "except BaseException:\n"
        "    traceback.print_exc()\n"
        "    sys.exit(1)\n"
        "results = []\n"
        "for name, value in list(namespace.items()):\n"
        '    if name.startswith("test_") and callable(value):\n'
        "        try:\n"
        "            value()\n"
        '            results.append({"name": name, "passed": True})\n'
        "        except BaseException as exc:\n"
        "            results.append(\n"
        '                {"name": name, "passed": False, "error": f"{type(exc).__name__}: {exc}"}\n'
        "            )\n"
        f'print("{TEST_RESULTS_MARKER}" + json.dumps(results))\n'
        'passed = sum(1 for item in results if item["passed"])\n'
        "sys.exit(0 if results and passed == len(results) else 1)\n"
    )


def _run_docker_script(
    script: str,
    *,
    timeout: int,
    network_isolated: bool,
    cfg: Settings,
    with_tests: bool,
) -> ExecutionResult:
    started = time.time()
    name = f"codepilot-sbx-{uuid.uuid4().hex[:12]}"
    cmd = build_docker_command(
        timeout=timeout,
        network_isolated=network_isolated,
        cfg=cfg,
        container_name=name,
    )
    try:
        proc = subprocess.run(
            cmd,
            input=script,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 5,
        )
    except subprocess.TimeoutExpired:
        _force_remove_container(cfg, name)
        elapsed = time.time() - started
        stderr = f"Execution timed out after {timeout}s"
        return ExecutionResult(
            exit_code=-1,
            stdout="",
            stderr=stderr,
            execution_time=elapsed,
            timed_out=True,
            resources={"sandbox": "docker", "runtime": cfg.sandbox_runtime or "runc"},
            symptoms=_symptom_for(-1, "", stderr, True, elapsed),
            backend="docker",
        )
    except FileNotFoundError:
        return _unavailable("docker executable not found", started, "docker")
    except OSError as exc:
        return _unavailable(str(exc), started, "docker")

    elapsed = time.time() - started
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    combined_err = stderr.lower()
    if proc.returncode != 0 and (
        "cannot connect to the docker daemon" in combined_err
        or "docker daemon is not running" in combined_err
        or "no such image" in combined_err
        or "unable to find image" in combined_err
        or ("runtime" in combined_err and "not found" in combined_err)
        or "unknown or invalid runtime name" in combined_err
    ):
        return _unavailable(stderr.strip()[:500], started, "docker")

    result = _result_from_raw(
        exit_code=proc.returncode,
        stdout=_trim(stdout, cfg.sandbox_output_limit_bytes),
        stderr=_trim(stderr, cfg.sandbox_output_limit_bytes),
        elapsed=elapsed,
        timed_out=False,
        backend="docker",
        with_tests=with_tests,
        runtime=cfg.sandbox_runtime or "runc",
    )
    return result


def _force_remove_container(cfg: Settings, name: str) -> None:
    prefix = _docker_prefix(cfg)
    for args in (["kill", name], ["rm", "-f", name]):
        try:
            subprocess.run(prefix + args, capture_output=True, timeout=10)
        except Exception:
            pass


def _result_from_raw(
    *,
    exit_code: int,
    stdout: str,
    stderr: str,
    elapsed: float,
    timed_out: bool,
    backend: str,
    with_tests: bool,
    runtime: str = "",
) -> ExecutionResult:
    tests_run = tests_passed = tests_failed = 0
    failures: tuple[str, ...] = ()
    if with_tests:
        stdout, raw_results = _parse_test_results(stdout)
        tests_run = len(raw_results)
        tests_passed = sum(1 for item in raw_results if item.get("passed"))
        failed = [item for item in raw_results if not item.get("passed")]
        tests_failed = len(failed)
        failures = tuple(
            f"{item.get('name', 'test')}: {item.get('error', 'failed')}" for item in failed
        )
        if failures:
            stderr = (stderr + "\n" + "\n".join(failures)).strip()
    if timed_out and not stderr:
        stderr = "Execution timed out"
    symptoms = _symptom_for(exit_code, stdout, stderr, timed_out, elapsed)
    return ExecutionResult(
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        execution_time=elapsed,
        timed_out=timed_out,
        resources={"sandbox": backend, "runtime": runtime or backend},
        symptoms=symptoms,
        tests_run=tests_run,
        tests_passed=tests_passed,
        tests_failed=tests_failed,
        test_failures=failures,
        backend=backend,
    )


def execute_code(
    code: str,
    timeout: int | None = None,
    network_isolated: bool = True,
    cfg: Settings | None = None,
    **legacy_kwargs: Any,
) -> ExecutionResult:
    """Execute Python code in the sandbox selected by configuration."""
    config = cfg or default_settings
    limit = timeout or SANDBOX_TIMEOUT_SECONDS
    backend = (config.sandbox_backend or "docker").strip().lower()
    script = _sanitize_code(code)

    if backend == "wandbox":
        from codepilot_ai.sandbox_runner.wandbox import execute_on_wandbox

        return execute_on_wandbox(script, timeout=limit, cfg=config, with_tests=False)
    if backend == "paizaio":
        from codepilot_ai.sandbox_runner.paizaio import execute_on_paiza

        return execute_on_paiza(script, timeout=limit, cfg=config, with_tests=False)
    if backend != "docker":
        started = time.time()
        return _unavailable(f"unknown sandbox backend '{backend}'", started, backend)
    return _run_docker_script(
        script,
        timeout=limit,
        network_isolated=network_isolated,
        cfg=config,
        with_tests=False,
    )


def execute_with_tests(
    code: str,
    test_code: str,
    timeout: int | None = None,
    network_isolated: bool = True,
    cfg: Settings | None = None,
    **legacy_kwargs: Any,
) -> ExecutionResult:
    """Run module code and stdlib test functions in the sandbox.

    Test functions are top-level ``test_*`` callables defined in ``test_code``.
    They can call functions either through ``solution.<name>`` or directly.
    """
    config = cfg or default_settings
    limit = timeout or SANDBOX_TIMEOUT_SECONDS
    backend = (config.sandbox_backend or "docker").strip().lower()
    script = _compose_test_script(code, test_code)

    if backend == "wandbox":
        from codepilot_ai.sandbox_runner.wandbox import execute_on_wandbox

        return execute_on_wandbox(script, timeout=limit, cfg=config, with_tests=True)
    if backend == "paizaio":
        from codepilot_ai.sandbox_runner.paizaio import execute_on_paiza

        return execute_on_paiza(script, timeout=limit, cfg=config, with_tests=True)
    if backend != "docker":
        started = time.time()
        return _unavailable(f"unknown sandbox backend '{backend}'", started, backend)
    return _run_docker_script(
        script,
        timeout=limit,
        network_isolated=network_isolated,
        cfg=config,
        with_tests=True,
    )


def hello_world() -> ExecutionResult:
    return execute_code('print("Hello, World!")')


def simple_assert() -> ExecutionResult:
    return execute_code('x = 1 + 1\nassert x == 2\nprint("Assertion passed")')


def failing_assert() -> ExecutionResult:
    return execute_code("x = 1 + 1\nassert x == 3\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Sandbox execution tester")
    parser.add_argument("code", help="Python code to execute")
    args = parser.parse_args()
    outcome = execute_code(args.code)
    print(f"Exit code: {outcome.exit_code}")
    print(f"Stdout: {outcome.stdout}")
    print(f"Stderr: {outcome.stderr}")
    print(f"Timed out: {outcome.timed_out}")
    print(f"Execution time: {outcome.execution_time:.2f}s")
    for symptom in outcome.symptoms:
        print(f"  - {symptom.error_type}: {symptom.error_message}")
