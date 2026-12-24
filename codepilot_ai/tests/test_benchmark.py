from __future__ import annotations

from codepilot_ai.evaluation.benchmark import evaluate_code, load_tasks

CORRECT_GCD = "def gcd(a, b):\n    if b == 0:\n        return a\n    return gcd(b, a % b)\n"
BUGGY_GCD = "def gcd(a, b):\n    if b == 0:\n        return a\n    return gcd(a % b, b)\n"


def test_load_tasks_finds_quixbugs_tasks() -> None:
    tasks = load_tasks(limit=3)
    assert len(tasks) == 3
    assert all(task.testcases for task in tasks)
    assert any(task.name == "gcd" for task in load_tasks())


def test_evaluate_correct_code_passes_all_testcases() -> None:
    gcd = next(task for task in load_tasks() if task.name == "gcd")
    result = evaluate_code(CORRECT_GCD, "gcd", gcd.testcases)
    assert result["load_error"] is None
    assert all(item["passed"] for item in result["results"])


def test_evaluate_buggy_code_fails_some_testcases() -> None:
    gcd = next(task for task in load_tasks() if task.name == "gcd")
    result = evaluate_code(BUGGY_GCD, "gcd", gcd.testcases)
    assert any(not item["passed"] for item in result["results"])


def test_evaluate_broken_code_reports_failure_without_crashing() -> None:
    gcd = next(task for task in load_tasks() if task.name == "gcd")
    result = evaluate_code("def gcd(:\n", "gcd", gcd.testcases)
    assert result["load_error"] is not None
    assert all(not item["passed"] for item in result["results"])
