from __future__ import annotations

import os

import pytest

from codepilot_ai.config import Settings
from codepilot_ai.sandbox_runner.execution import (
    TEST_RESULTS_MARKER,
    _compose_test_script,
    _parse_test_results,
    _sanitize_code,
    build_docker_command,
    execute_code,
    execute_with_tests,
    sandbox_info,
)


def test_docker_command_has_hardening_flags() -> None:
    cfg = Settings(_env_file=None, sandbox_memory="128m", sandbox_cpus="0.25")  # type: ignore[call-arg]
    cmd = build_docker_command(timeout=10, cfg=cfg, container_name="codepilot-test")
    joined = " ".join(cmd)
    for flag in (
        "--read-only",
        "--network=none",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        "--pids-limit=64",
        "--memory=128m",
        "--cpus=0.25",
        "--user 65534:65534",
        "--name codepilot-test",
    ):
        assert flag in joined
    assert cmd[-2:] == ["python", "-"]


def test_docker_command_adds_gvisor_runtime_when_configured() -> None:
    cfg = Settings(_env_file=None, sandbox_runtime="runsc")  # type: ignore[call-arg]
    cmd = build_docker_command(timeout=10, cfg=cfg)
    assert "--runtime" in cmd
    assert cmd[cmd.index("--runtime") + 1] == "runsc"
    assert sandbox_info(cfg)["tier"] == "tier1-gvisor"


def test_sanitize_code_comments_out_blocked_imports() -> None:
    sanitized = _sanitize_code("import os\nimport math\nprint(math.pi)\n")
    assert "# blocked: dangerous import" in sanitized
    assert "import math" in sanitized
    assert "import os" not in sanitized


def test_test_runner_script_contains_marker_and_parses_results() -> None:
    script = _compose_test_script("def f():\n    return 1\n", "def test_f():\n    assert solution.f() == 1\n")
    assert TEST_RESULTS_MARKER in script
    stdout = 'hello\n' + TEST_RESULTS_MARKER + '[{"name": "test_f", "passed": true}]'
    cleaned, results = _parse_test_results(stdout)
    assert cleaned == "hello"
    assert results == [{"name": "test_f", "passed": True}]


@pytest.mark.skipif(
    os.environ.get("CODEPILOT_RUN_SANDBOX_TESTS") != "1",
    reason="set CODEPILOT_RUN_SANDBOX_TESTS=1 to run Docker sandbox integration tests",
)
def test_docker_sandbox_executes_code_and_tests() -> None:
    result = execute_code("print(6 * 7)")
    assert result.sandbox_available
    assert result.exit_code == 0
    assert result.stdout.strip() == "42"
    assert result.backend == "docker"

    blocked = execute_code("import os\nprint(os.getcwd())")
    assert blocked.exit_code != 0
    assert "blocked" in blocked.stderr or "NameError" in blocked.stderr

    tests = execute_with_tests(
        "def add(a, b):\n    return a + b\n",
        "def test_ok():\n    assert solution.add(2, 3) == 5\n\ndef test_bad():\n    assert solution.add(1, 1) == 3\n",
    )
    assert tests.sandbox_available
    assert tests.tests_run == 2
    assert tests.tests_passed == 1
    assert tests.tests_failed == 1
