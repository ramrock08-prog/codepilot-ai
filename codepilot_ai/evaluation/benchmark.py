"""QuixBugs repair benchmark harness (Phase 9).

Measures structured-output reliability, repair success and latency on a
versioned subset of the QuixBugs benchmark (v0, one-line Python defects).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from codepilot_ai.application.ai_schemas import RepairOutput
from codepilot_ai.application.ai_workflows import SYSTEM_PROMPT
from codepilot_ai.application.model_errors import ModelGatewayError
from codepilot_ai.application.model_gateway import ModelGateway
from codepilot_ai.config import Settings

DEFAULT_BENCHMARK_ROOT = Path(__file__).resolve().parents[2] / "benchmark" / "v0" / "quixbugs"

_EVAL_RUNNER = r"""
import json, sys
payload = json.loads(sys.stdin.read())
ns = {}
try:
    exec(payload["code"], ns)
except BaseException as exc:
    print(json.dumps({"load_error": f"{type(exc).__name__}: {exc}", "results": []}))
    sys.exit(0)
fn = ns.get(payload["name"])
results = []
for args, expected in payload["testcases"]:
    try:
        if not callable(fn):
            raise TypeError("function not found")
        actual = fn(*args)
        results.append({"passed": actual == expected})
    except BaseException as exc:
        results.append({"passed": False, "error": f"{type(exc).__name__}: {exc}"})
print(json.dumps({"results": results}))
"""


@dataclass(slots=True)
class BenchmarkTask:
    name: str
    buggy_code: str
    testcases: list[list[Any]]
    correct_code: str | None


@dataclass(slots=True)
class TaskOutcome:
    name: str
    schema_valid: bool
    first_pass_valid: bool
    all_tests_passed: bool
    tests_passed: int
    tests_total: int
    latency_ms: int
    attempts: int
    provider: str = ""
    model: str = ""
    error: str | None = None
    patched_code: str | None = None


def load_tasks(
    root: Path | None = None, names: list[str] | None = None, limit: int | None = None
) -> list[BenchmarkTask]:
    base = root or DEFAULT_BENCHMARK_ROOT
    programs = base / "python_programs"
    testcases_dir = base / "json_testcases"
    correct_dir = base / "correct_python_programs"
    tasks: list[BenchmarkTask] = []
    for tc_file in sorted(testcases_dir.glob("*.json")):
        name = tc_file.stem
        program = programs / f"{name}.py"
        if not program.exists():
            continue
        if names and name not in names:
            continue
        raw_text = tc_file.read_text(encoding="utf-8").strip()
        try:
            testcases = json.loads(raw_text)
        except json.JSONDecodeError:
            # QuixBugs stores testcases as JSON Lines in some files.
            testcases = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
        if not isinstance(testcases, list) or not testcases:
            continue
        correct_path = correct_dir / f"{name}.py"
        tasks.append(
            BenchmarkTask(
                name=name,
                buggy_code=program.read_text(encoding="utf-8"),
                testcases=testcases,
                correct_code=correct_path.read_text(encoding="utf-8") if correct_path.exists() else None,
            )
        )
        if limit is not None and len(tasks) >= limit:
            break
    return tasks


def evaluate_code(code: str, function_name: str, testcases: list[list[Any]], timeout: int = 5) -> dict[str, Any]:
    """Run testcases against model-authored code in an isolated subprocess."""
    payload = json.dumps({"code": code, "name": function_name, "testcases": testcases})
    env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    system_root = os.environ.get("SYSTEMROOT")
    if system_root:
        env["SYSTEMROOT"] = system_root
    with tempfile.TemporaryDirectory(prefix="codepilot-bench-") as tmp:
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", _EVAL_RUNNER],
                input=payload,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=tmp,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return {
                "results": [{"passed": False, "error": "timeout"} for _ in testcases],
                "load_error": "timeout",
                "timed_out": True,
            }
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}
    except (json.JSONDecodeError, IndexError):
        return {
            "results": [{"passed": False, "error": "runner error"} for _ in testcases],
            "load_error": proc.stderr[-300:],
        }
    results = data.get("results") or [{"passed": False, "error": "no result"} for _ in testcases]
    return {"results": results, "load_error": data.get("load_error")}


def _repair_prompt(task: BenchmarkTask) -> str:
    return (
        "The Python program below contains a single-line logic bug. Find and fix it. "
        "Return the complete fixed program in `patched_code`.\n\n"
        f"<untrusted_data name=\"program_name\">\n{task.name}\n</untrusted_data>\n\n"
        f"<untrusted_data name=\"source_code\">\n{task.buggy_code}\n</untrusted_data>\n\n"
        "The function may be tested on inputs that include zero and repeated values."
    )


async def run_repair_benchmark(
    *,
    provider: str,
    model: str,
    tasks: list[BenchmarkTask],
    settings: Settings | None = None,
    fallback_provider: str = "",
    fallback_model: str = "",
    limit_calls: int | None = None,
) -> dict[str, Any]:
    """Run the repair task for every task using the Model Gateway."""
    from codepilot_ai.infrastructure.providers.factory import build_providers

    cfg = settings or Settings(_env_file=None)  # type: ignore[call-arg]
    cfg = cfg.model_copy(
        update={
            "ai_provider": provider,
            "ai_fallback_provider": fallback_provider,
            "ollama_model": model if provider == "ollama" else cfg.ollama_model,
            "groq_model": model if provider == "groq" else cfg.groq_model,
            "gemini_model": model if provider == "gemini" else cfg.gemini_model,
            "ai_max_repair_attempts": 1,
        }
    )
    providers = build_providers(cfg)
    gateway = ModelGateway(providers, cfg)
    org_id = uuid.uuid4()
    outcomes: list[TaskOutcome] = []
    measured_tasks = tasks[:limit_calls] if limit_calls else tasks

    for task in measured_tasks:
        started = time.perf_counter()
        try:
            result = await gateway.generate(
                task="repair",
                prompt=_repair_prompt(task),
                schema=RepairOutput,
                system=SYSTEM_PROMPT,
                org_id=org_id,
                policy="external_allowed" if provider != "ollama" else "local_only",
                allowed_providers=[provider, fallback_provider] if provider != "ollama" else [],
                prompt_version="bench-repair-v1",
                extra_validator=_syntax_validator,
                use_cache=False,
            )
        except ModelGatewayError as exc:
            outcomes.append(
                TaskOutcome(
                    name=task.name,
                    schema_valid=False,
                    first_pass_valid=False,
                    all_tests_passed=False,
                    tests_passed=0,
                    tests_total=len(task.testcases),
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    attempts=0,
                    provider=provider,
                    model=model,
                    error=str(exc)[:400],
                )
            )
            continue
        evaluation = evaluate_code(result.data.patched_code, task.name, task.testcases)
        passed = sum(1 for item in evaluation["results"] if item.get("passed"))
        outcomes.append(
            TaskOutcome(
                name=task.name,
                schema_valid=True,
                first_pass_valid=result.attempts == 1,
                all_tests_passed=passed == len(task.testcases) and evaluation.get("load_error") is None,
                tests_passed=passed,
                tests_total=len(task.testcases),
                latency_ms=int((time.perf_counter() - started) * 1000),
                attempts=result.attempts,
                provider=result.provider,
                model=result.model,
                error=evaluation.get("load_error"),
                patched_code=result.data.patched_code,
            )
        )

    return _summarise(outcomes, provider=provider, model=model)


def _syntax_validator(data: RepairOutput) -> None:
    import ast

    try:
        ast.parse(data.patched_code)
    except SyntaxError as exc:
        raise ValueError(f"patched_code is not valid Python: {exc}") from exc


def _summarise(outcomes: list[TaskOutcome], *, provider: str, model: str) -> dict[str, Any]:
    total = len(outcomes)
    schema_valid = sum(1 for item in outcomes if item.schema_valid)
    first_pass = sum(1 for item in outcomes if item.first_pass_valid)
    solved = sum(1 for item in outcomes if item.all_tests_passed)
    latencies = sorted(item.latency_ms for item in outcomes)
    average_latency = round(sum(latencies) / total, 1) if total else 0.0
    p50 = latencies[len(latencies) // 2] if latencies else 0
    return {
        "provider": provider,
        "model": model,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tasks_total": total,
        "schema_valid": schema_valid,
        "schema_valid_rate": round(schema_valid / total, 3) if total else 0.0,
        "first_pass_valid": first_pass,
        "first_pass_valid_rate": round(first_pass / total, 3) if total else 0.0,
        "tasks_solved": solved,
        "task_success_rate": round(solved / total, 3) if total else 0.0,
        "avg_latency_ms": average_latency,
        "p50_latency_ms": p50,
        "outcomes": [asdict(item) for item in outcomes],
    }


def save_results(result: dict[str, Any], output_dir: Path | None = None) -> Path:
    target_dir = output_dir or (DEFAULT_BENCHMARK_ROOT.parents[2] / "results")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"{result['provider']}_{result['model'].replace(':', '-').replace('/', '-')}_{stamp}.json"
    path = target_dir / filename
    path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return path


def run_cli_benchmark(**kwargs: Any) -> dict[str, Any]:
    return asyncio.run(run_repair_benchmark(**kwargs))
