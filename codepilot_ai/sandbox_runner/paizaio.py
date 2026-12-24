"""Remote PaizaIO backend for public demo deployments without a Docker daemon.

Executes code on PaizaIO's public runner API (guest key). Results are labelled
``backend="paizaio"``. The deployment docs explain the data-policy tradeoff:
source code leaves the deployment, so only use demo code on public instances.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from codepilot_ai.config import Settings
from codepilot_ai.config import settings as default_settings


def execute_on_paiza(
    script: str,
    *,
    timeout: int,
    cfg: Settings | None = None,
    with_tests: bool = False,
) -> Any:
    from codepilot_ai.sandbox_runner.execution import (
        ExecutionResult,
        _result_from_raw,
        _unavailable,
    )

    config = cfg or default_settings
    started = time.time()
    base = config.paiza_url.rstrip("/")

    def _timed_out() -> ExecutionResult:
        elapsed = time.time() - started
        stderr = f"Execution timed out after {timeout}s"
        return _result_from_raw(
            exit_code=-1,
            stdout="",
            stderr=stderr,
            elapsed=elapsed,
            timed_out=True,
            backend="paizaio",
            with_tests=with_tests,
            runtime="paizaio",
        )

    try:
        with httpx.Client(timeout=30.0, headers={"User-Agent": "CodePilotAI/0.2"}) as client:
            create = client.post(
                f"{base}/runners/create",
                data={
                    "source_code": script,
                    "language": config.paiza_language,
                    "api_key": "guest",
                },
            )
            create.raise_for_status()
            runner_id = str(create.json().get("id") or "")
            if not runner_id:
                return _unavailable("paizaio did not return a runner id", started, "paizaio")

            deadline = started + timeout + 15
            details: dict[str, Any] = {}
            while time.time() < deadline:
                time.sleep(0.8)
                poll = client.get(
                    f"{base}/runners/get_details",
                    params={"id": runner_id, "api_key": "guest"},
                )
                poll.raise_for_status()
                details = poll.json()
                if details.get("status") == "completed":
                    break
                if details.get("status") in ("failed", "canceled"):
                    break
            else:
                return _timed_out()
    except (httpx.HTTPError, ValueError) as exc:
        return _unavailable(f"paizaio request failed: {exc}", started, "paizaio")

    if details.get("status") != "completed" and not details.get("exit_code"):
        return _unavailable(
            f"paizaio runner did not complete: {details.get('error') or details.get('status')}",
            started,
            "paizaio",
        )

    stdout = str(details.get("stdout") or "")
    stderr = str(details.get("stderr") or "")
    result_flag = str(details.get("result") or "")
    raw_exit = details.get("exit_code")
    try:
        exit_code = int(str(raw_exit)) if raw_exit not in (None, "") else 0
    except ValueError:
        exit_code = 1
    timed_out = result_flag == "timeout"
    if timed_out:
        exit_code = -1
        stderr = stderr or f"Execution timed out after {timeout}s"
    elif result_flag in ("failure", "internal_error") and exit_code == 0:
        exit_code = 1

    elapsed = time.time() - started
    return _result_from_raw(
        exit_code=exit_code,
        stdout=stdout[-config.sandbox_output_limit_bytes :],
        stderr=stderr[-config.sandbox_output_limit_bytes :],
        elapsed=elapsed,
        timed_out=timed_out,
        backend="paizaio",
        with_tests=with_tests,
        runtime="paizaio",
    )
