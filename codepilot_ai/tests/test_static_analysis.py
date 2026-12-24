from __future__ import annotations

from codepilot_ai.application.static_analysis import scan_python_source
from codepilot_ai.integrations.bandit import normalize_bandit_diagnostics, to_sarif_bandit


def test_scan_clean_code_has_no_high_severity_findings() -> None:
    report = scan_python_source("def add(a: int, b: int) -> int:\n    return a + b\n")
    assert report.high_severity_count == 0
    assert report.errors == []


def test_scan_detects_undefined_name_and_high_risk_ruff_rule() -> None:
    report = scan_python_source("def broken():\n    return undefined_name + 1\n")
    assert any(finding.rule_id == "F821" for finding in report.findings)
    assert report.high_severity_count >= 1


def test_scan_detects_bandit_eval() -> None:
    report = scan_python_source("def run(text: str):\n    return eval(text)\n")
    bandit_findings = [finding for finding in report.findings if finding.source == "bandit"]
    assert any(finding.rule_id == "B307" for finding in bandit_findings)


def test_bandit_normalisation_and_sarif_roundtrip(tmp_path) -> None:
    target = tmp_path / "app.py"
    target.write_text("eval('1')\n", encoding="utf-8")
    raw_sarif_results = [
        {
            "ruleId": "B307",
            "level": "error",
            "message": {"text": "Use of possibly insecure function - consider using safer ast.literal_eval."},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": "app.py"},
                        "region": {"startLine": 1, "startColumn": 1},
                    }
                }
            ],
        }
    ]
    normalized = normalize_bandit_diagnostics(raw_sarif_results, str(tmp_path))
    assert len(normalized) == 1
    assert normalized[0]["rule_id"] == "B307"
    assert normalized[0]["severity"] == "HIGH"
    assert normalized[0]["relative_path"] == "app.py"

    sarif = to_sarif_bandit(normalized, str(tmp_path))
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["results"][0]["ruleId"] == "B307"

    outside = [dict(raw_sarif_results[0], locations=[{"physicalLocation": {"artifactLocation": {"uri": "../../etc/passwd"}, "region": {"startLine": 1}}}])]
    assert normalize_bandit_diagnostics(outside, str(tmp_path)) == []
