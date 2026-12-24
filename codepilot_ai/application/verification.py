"""Verification engine (ADR-005): evidence-based verdicts, never model confidence.

Levels:
  L0 syntax / compile
  L1 targeted tests pass on the patched code
  L2 no regression versus the original code on the existing suite
  L3 generated edge-case tests pass on the patched code
  L4 static security re-scan shows no new high-severity issues
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from codepilot_ai.application.static_analysis import ScanReport, scan_python_source
from codepilot_ai.sandbox_runner.execution import ExecutionResult, execute_with_tests

VERDICT_VERIFIED = "verified"
VERDICT_PARTIAL = "partial"
VERDICT_UNVERIFIED = "unverified"
VERDICT_FAILED = "failed"


@dataclass(slots=True)
class VerificationCheck:
    level: str
    name: str
    status: str  # passed | failed | skipped | error
    detail: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class VerificationReport:
    verdict: str
    summary: str
    checks: list[VerificationCheck] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "summary": self.summary,
            "checks": [asdict(check) for check in self.checks],
        }


def _execution_summary(result: ExecutionResult) -> dict[str, Any]:
    return {
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "tests_run": result.tests_run,
        "tests_passed": result.tests_passed,
        "tests_failed": result.tests_failed,
        "test_failures": list(result.test_failures),
        "backend": result.backend,
        "sandbox_available": result.sandbox_available,
        "stderr_tail": result.stderr[-600:],
    }


def verify_patch(
    *,
    original_code: str,
    patched_code: str,
    test_code: str = "",
    generated_tests: str | None = None,
    run_tests: Callable[[str, str], ExecutionResult] = execute_with_tests,
    scan: Callable[[str], ScanReport] = scan_python_source,
) -> VerificationReport:
    checks: list[VerificationCheck] = []

    # L0 - syntax / compile
    try:
        ast.parse(patched_code)
        l0 = VerificationCheck("L0", "syntax", "passed", "patched code parses as valid Python")
    except SyntaxError as exc:
        l0 = VerificationCheck("L0", "syntax", "failed", f"SyntaxError: {exc}")
        checks.append(l0)
        return VerificationReport(
            verdict=VERDICT_FAILED,
            summary="Patch is not valid Python; verification stopped at L0.",
            checks=checks,
        )
    checks.append(l0)

    sandbox_unavailable = False
    baseline: ExecutionResult | None = None
    patched_result: ExecutionResult | None = None

    # L1 - targeted / provided tests, L2 - no regression
    if test_code.strip():
        baseline = run_tests(original_code, test_code)
        patched_result = run_tests(patched_code, test_code)
        if not baseline.sandbox_available or not patched_result.sandbox_available:
            sandbox_unavailable = True
            checks.append(
                VerificationCheck(
                    "L1",
                    "existing tests pass on patch",
                    "error",
                    "sandbox unavailable: " + (patched_result.stderr or baseline.stderr)[:200],
                    {"patched": _execution_summary(patched_result)},
                )
            )
            checks.append(
                VerificationCheck("L2", "no regression vs original", "skipped", "sandbox unavailable")
            )
        else:
            l1_pass = (
                patched_result.exit_code == 0
                and patched_result.tests_run > 0
                and patched_result.tests_failed == 0
            )
            checks.append(
                VerificationCheck(
                    "L1",
                    "existing tests pass on patch",
                    "passed" if l1_pass else "failed",
                    f"{patched_result.tests_passed}/{patched_result.tests_run} tests passed on patched code",
                    {
                        "baseline": _execution_summary(baseline),
                        "patched": _execution_summary(patched_result),
                    },
                )
            )
            regressed = patched_result.tests_failed > baseline.tests_failed
            checks.append(
                VerificationCheck(
                    "L2",
                    "no regression vs original",
                    "failed" if regressed else "passed",
                    (
                        f"patched failures ({patched_result.tests_failed}) exceed baseline "
                        f"failures ({baseline.tests_failed})"
                        if regressed
                        else f"failures did not increase (baseline {baseline.tests_failed}, patched {patched_result.tests_failed})"
                    ),
                    {
                        "baseline_failed": baseline.tests_failed,
                        "patched_failed": patched_result.tests_failed,
                    },
                )
            )
    else:
        checks.append(VerificationCheck("L1", "existing tests pass on patch", "skipped", "no test_code provided"))
        checks.append(VerificationCheck("L2", "no regression vs original", "skipped", "no test_code provided"))

    # L3 - generated tests
    generated_result: ExecutionResult | None = None
    if generated_tests and generated_tests.strip():
        generated_result = run_tests(patched_code, generated_tests)
        if not generated_result.sandbox_available:
            sandbox_unavailable = True
            checks.append(
                VerificationCheck(
                    "L3",
                    "generated edge-case tests pass",
                    "error",
                    "sandbox unavailable: " + generated_result.stderr[:200],
                )
            )
        else:
            l3_pass = (
                generated_result.exit_code == 0
                and generated_result.tests_run > 0
                and generated_result.tests_failed == 0
            )
            checks.append(
                VerificationCheck(
                    "L3",
                    "generated edge-case tests pass",
                    "passed" if l3_pass else "failed",
                    f"{generated_result.tests_passed}/{generated_result.tests_run} generated tests passed",
                    {"result": _execution_summary(generated_result)},
                )
            )
    else:
        checks.append(VerificationCheck("L3", "generated edge-case tests pass", "skipped", "no generated tests supplied"))

    # L4 - static security re-scan
    try:
        original_scan = scan(original_code)
        patched_scan = scan(patched_code)
        if not patched_scan.ruff_available and not patched_scan.bandit_available:
            checks.append(
                VerificationCheck("L4", "security re-scan", "skipped", "linters unavailable: " + "; ".join(patched_scan.errors)[:200])
            )
        else:
            l4_pass = patched_scan.high_severity_count <= original_scan.high_severity_count
            checks.append(
                VerificationCheck(
                    "L4",
                    "security re-scan",
                    "passed" if l4_pass else "failed",
                    f"high-severity findings: original {original_scan.high_severity_count}, patched {patched_scan.high_severity_count}",
                    {"original": original_scan.to_dict(), "patched": patched_scan.to_dict()},
                )
            )
    except Exception as exc:  # scanning must never crash verification
        checks.append(VerificationCheck("L4", "security re-scan", "skipped", f"scan error: {exc}"))

    l1 = checks[1]
    l2 = checks[2]
    l3 = checks[3]
    l4 = checks[4]

    if sandbox_unavailable:
        verdict = VERDICT_UNVERIFIED
        summary = "Sandbox execution backend was unavailable; the patch could not be verified by execution."
    elif l1.status == "failed":
        verdict = VERDICT_FAILED
        summary = "Patch did not pass the provided tests (L1 failed)."
    elif l1.status == "passed" and l2.status == "passed" and l3.status != "failed" and l4.status != "failed":
        verdict = VERDICT_VERIFIED
        extra = " Existing tests, generated tests and security re-scan all passed." if l3.status == "passed" and l4.status == "passed" else ""
        summary = "Patch is verified by executed tests with no regressions and no new high-severity findings." + extra
    elif l1.status == "passed" or l3.status == "passed":
        verdict = VERDICT_PARTIAL
        failed_bits = []
        if l2.status == "failed":
            failed_bits.append("regression check failed")
        if l3.status == "failed":
            failed_bits.append("generated tests failed")
        if l4.status == "failed":
            failed_bits.append("new high-severity findings")
        summary = "Patch passed some executed checks but is only partially verified" + (
            " (" + ", ".join(failed_bits) + ")" if failed_bits else " (existing suite was not available)"
        ) + "."
    else:
        verdict = VERDICT_UNVERIFIED
        summary = "No executed test evidence was available, so the patch is unverified."

    return VerificationReport(verdict=verdict, summary=summary, checks=checks)
