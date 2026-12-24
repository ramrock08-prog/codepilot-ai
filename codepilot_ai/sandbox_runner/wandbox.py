"""Remote Wandbox backend for public demo deployments without a Docker daemon.

Executes code on the Wandbox service. Results are labelled ``backend="wandbox"``
and deployment docs explain the data-policy tradeoff: source code leaves the
deployment, so this backend is intended for the public demo dataset only.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from codepilot_ai.config import Settings
from codepilot_ai.config import settings as default_settings


def execute_on_wandbox(
    script: str,
    *,
    timeout: int,
    cfg: Settings | None = None,
    with_tests: bool = False,
) -> Any:
    from codepilot_ai.sandbox_runner.execution import (
        _result_from_raw,
        _unavailable,
    )

    config = cfg or default_settings
    started = time.time()
    payload = {
        "code": script,
        "compiler": config.wandbox_compiler,
        "stdin": "",
        "save": False,
    }
    try:
        with httpx.Client(timeout=timeout + 20, headers={"User-Agent": "CodePilotAI/0.2"}) as client:
            response = client.post(f"{config.wandbox_url.rstrip('/')}/api/compile.json", json=payload)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return _unavailable(f"wandbox request failed: {exc}", started, "wandbox")

    compiler_error = str(data.get("compiler_error") or "")
    stdout = str(data.get("program_output") or "")
    stderr = str(data.get("program_error") or "")
    status_raw = str(data.get("status") or "0")
    try:
        exit_code = int(status_raw)
    except ValueError:
        exit_code = 1
    if compiler_error:
        stderr = (stderr + "\n" + compiler_error).strip()
        exit_code = exit_code or 1
    signal = str(data.get("signal") or "")
    timed_out = bool(signal) and signal.upper() in {"SIGKILL", "SIGTERM", "SIGXCPU"}
    elapsed = time.time() - started
    return _result_from_raw(
        exit_code=exit_code,
        stdout=stdout[-config.sandbox_output_limit_bytes :],
        stderr=stderr[-config.sandbox_output_limit_bytes :],
        elapsed=elapsed,
        timed_out=timed_out,
        backend="wandbox",
        with_tests=with_tests,
        runtime="wandbox",
    )
