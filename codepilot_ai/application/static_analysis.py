"""Deterministic static analysis (Ruff + Bandit) over source snippets."""

from __future__ import annotations

import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from codepilot_ai.integrations import bandit as bandit_adapter
from codepilot_ai.integrations import ruff as ruff_adapter

HIGH_RISK_RUFF_RULES = frozenset({"F821", "F811", "E999", "E902"})


@dataclass(slots=True)
class ScanFinding:
    source: str
    rule_id: str
    severity: str
    message: str
    line_number: int
    column_number: int


@dataclass(slots=True)
class ScanReport:
    findings: list[ScanFinding] = field(default_factory=list)
    high_severity_count: int = 0
    errors: list[str] = field(default_factory=list)
    ruff_available: bool = True
    bandit_available: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "findings": [asdict(item) for item in self.findings],
            "high_severity_count": self.high_severity_count,
            "errors": self.errors,
            "ruff_available": self.ruff_available,
            "bandit_available": self.bandit_available,
        }


def scan_python_source(code: str, filename: str = "solution.py") -> ScanReport:
    """Run Ruff and Bandit against a single Python source snippet.

    The snippet is written to a temporary directory and linters are invoked on
    that file only; nothing from the snippet is imported or executed here.
    """
    report = ScanReport()
    with tempfile.TemporaryDirectory(prefix="codepilot-scan-") as tmp:
        target = Path(tmp) / filename
        target.write_text(code, encoding="utf-8")

        try:
            raw_ruff = ruff_adapter.run_ruff([str(target)])
            normalized = ruff_adapter.normalize_diagnostics(raw_ruff, tmp)
            for item in normalized:
                location = item.get("location", {}) or {}
                severity = str(item.get("severity") or "error").lower()
                report.findings.append(
                    ScanFinding(
                        source="ruff",
                        rule_id=str(item.get("code") or "unknown"),
                        severity="HIGH" if item.get("code") in HIGH_RISK_RUFF_RULES else severity.upper() if severity in ("error", "warning") else severity,
                        message=str(item.get("message") or ""),
                        line_number=int(location.get("row") or 1),
                        column_number=int(location.get("column") or 1),
                    )
                )
        except Exception as exc:  # linter missing or crashed
            report.ruff_available = False
            report.errors.append(f"ruff: {exc}")

        try:
            raw_bandit = bandit_adapter.run_bandit([str(target)])
            normalized_bandit = bandit_adapter.normalize_bandit_diagnostics(raw_bandit, tmp)
            for item in normalized_bandit:
                report.findings.append(
                    ScanFinding(
                        source="bandit",
                        rule_id=str(item["rule_id"]),
                        severity=str(item["severity"]),
                        message=str(item["description"]),
                        line_number=int(item["line_number"]),
                        column_number=int(item["column_number"]),
                    )
                )
        except Exception as exc:
            report.bandit_available = False
            report.errors.append(f"bandit: {exc}")

    report.high_severity_count = sum(
        1
        for finding in report.findings
        if finding.severity.upper() in ("HIGH", "CRITICAL")
        or (finding.source == "ruff" and finding.rule_id in HIGH_RISK_RUFF_RULES)
    )
    return report
