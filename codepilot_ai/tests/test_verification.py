from __future__ import annotations

from codepilot_ai.application.static_analysis import ScanFinding, ScanReport
from codepilot_ai.application.verification import (
    VERDICT_FAILED,
    VERDICT_PARTIAL,
    VERDICT_UNVERIFIED,
    VERDICT_VERIFIED,
    verify_patch,
)
from codepilot_ai.sandbox_runner.execution import ExecutionResult

ORIGINAL = "def gcd(a, b):\n    if b == 0:\n        return a\n    return gcd(a % b, b)\n"
PATCHED = "def gcd(a, b):\n    if b == 0:\n        return a\n    return gcd(b, a % b)\n"
TESTS = "def test_gcd():\n    assert solution.gcd(35, 21) == 7\n"

GOOD_SCAN = ScanReport(findings=[], high_severity_count=0)


def fake_run_tests(results):
    """Return a run_tests function driven by (code, tests) -> spec dict."""

    def _run(code: str, tests: str) -> ExecutionResult:
        if code.strip() == ORIGINAL.strip() and "test_gcd" in tests:
            passed, total, failed, code_exit = 0, 1, 1, 1
            failures = ("test_gcd: AssertionError",)
        elif code.strip() == PATCHED.strip() and "test_gcd" in tests:
            passed, total, failed, code_exit = 1, 1, 0, 0
            failures = ()
        else:
            spec = results(tests) if callable(results) else {"passed": 1, "total": 1, "failed": 0, "exit": 0}
            passed = spec["passed"]
            total = spec["total"]
            failed = spec["failed"]
            code_exit = spec["exit"]
            failures = tuple(spec.get("failures", ()))
        return ExecutionResult(
            exit_code=code_exit,
            stdout="",
            stderr="\n".join(failures),
            execution_time=0.1,
            timed_out=False,
            tests_run=total,
            tests_passed=passed,
            tests_failed=failed,
            test_failures=failures,
        )

    return _run


def test_verified_patch_passes_all_checks() -> None:
    report = verify_patch(
        original_code=ORIGINAL,
        patched_code=PATCHED,
        test_code=TESTS,
        generated_tests="def test_extra():\n    assert solution.gcd(12, 15) == 3\n",
        run_tests=fake_run_tests(None),
        scan=lambda code: GOOD_SCAN,
    )
    assert report.verdict == VERDICT_VERIFIED
    statuses = {check.level: check.status for check in report.checks}
    assert statuses == {"L0": "passed", "L1": "passed", "L2": "passed", "L3": "passed", "L4": "passed"}


def test_patch_failing_tests_is_failed() -> None:
    def run(code: str, tests: str) -> ExecutionResult:
        return ExecutionResult(
            exit_code=1,
            stdout="",
            stderr="AssertionError",
            execution_time=0.1,
            timed_out=False,
            tests_run=1,
            tests_passed=0,
            tests_failed=1,
            test_failures=("test_gcd: AssertionError",),
        )

    report = verify_patch(
        original_code=ORIGINAL,
        patched_code=PATCHED,
        test_code=TESTS,
        run_tests=run,
        scan=lambda code: GOOD_SCAN,
    )
    assert report.verdict == VERDICT_FAILED
    assert report.checks[1].status == "failed"


def test_syntax_error_fails_at_l0() -> None:
    report = verify_patch(
        original_code=ORIGINAL,
        patched_code="def broken(:\n",
        test_code=TESTS,
        run_tests=fake_run_tests(None),
    )
    assert report.verdict == VERDICT_FAILED
    assert [check.level for check in report.checks] == ["L0"]


def test_no_tests_means_unverified() -> None:
    report = verify_patch(
        original_code=ORIGINAL,
        patched_code=PATCHED,
        test_code="",
        run_tests=fake_run_tests(None),
        scan=lambda code: GOOD_SCAN,
    )
    assert report.verdict == VERDICT_UNVERIFIED
    assert report.checks[1].status == "skipped"


def test_generated_test_failure_makes_verdict_partial() -> None:
    def generated_spec(tests: str) -> dict:
        return {"passed": 0, "total": 1, "failed": 1, "exit": 1, "failures": ("test_extra: AssertionError",)}

    report = verify_patch(
        original_code=ORIGINAL,
        patched_code=PATCHED,
        test_code=TESTS,
        generated_tests="def test_extra():\n    assert solution.gcd(1, 1) == 99\n",
        run_tests=fake_run_tests(generated_spec),
        scan=lambda code: GOOD_SCAN,
    )
    assert report.verdict == VERDICT_PARTIAL
    assert report.checks[3].status == "failed"


def test_new_high_severity_finding_makes_verdict_partial() -> None:
    bad_scan = ScanReport(
        findings=[ScanFinding("bandit", "B307", "HIGH", "eval detected", 1, 1)],
        high_severity_count=1,
    )

    def scan(code: str) -> ScanReport:
        return bad_scan if code.strip() == PATCHED.strip() else GOOD_SCAN

    report = verify_patch(
        original_code=ORIGINAL,
        patched_code=PATCHED,
        test_code=TESTS,
        run_tests=fake_run_tests(None),
        scan=scan,
    )
    assert report.verdict == VERDICT_PARTIAL
    assert report.checks[4].status == "failed"


def test_unavailable_sandbox_is_unverified_not_verified() -> None:
    def run(code: str, tests: str) -> ExecutionResult:
        return ExecutionResult(
            exit_code=-2,
            stdout="",
            stderr="sandbox_unavailable",
            execution_time=0.0,
            timed_out=False,
            sandbox_available=False,
            backend="docker",
        )

    report = verify_patch(
        original_code=ORIGINAL,
        patched_code=PATCHED,
        test_code=TESTS,
        run_tests=run,
        scan=lambda code: GOOD_SCAN,
    )
    assert report.verdict == VERDICT_UNVERIFIED
    assert report.checks[1].status == "error"
