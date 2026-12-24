import json

from codepilot_ai.application.normalisation import (
    finding_to_outbox,
    normalise_and_publish,
    normalise_bandit,
    normalise_ruff,
)


def test_normalise_ruff() -> None:
    diag = {
        "code": "E701",
        "severity": "error",
        "message": "multiple statements on one line",
        "relative_path": "app.py",
        "location": {"row": 5, "column": 10},
        "end_location": {"row": 5, "column": 20},
    }
    finding = normalise_ruff(diag)
    assert finding.rule_id == "E701"
    assert finding.severity == "error"
    assert finding.title == "multiple statements on one line"
    assert finding.file_path == "app.py"
    assert finding.line_number == 5
    assert finding.column_number == 10


def test_normalise_bandit() -> None:
    diag = {
        "test_id": "B101",
        "issue_severity": "high",
        "description": "use of eval() detected",
        "relative_path": "app.py",
        "locations": [{"physicalLocation": {"region": {"start_line": 3, "start_column": 5}}}],
    }
    finding = normalise_bandit(diag)
    assert finding.rule_id == "B101"
    assert finding.severity == "HIGH"
    assert finding.title == "use of eval() detected"
    assert finding.file_path == "app.py"
    assert finding.line_number == 3
    assert finding.column_number == 5


def test_finding_to_outbox() -> None:
    finding = normalise_ruff({
        "code": "E701",
        "severity": "error",
        "message": "test",
        "relative_path": "app.py",
        "location": {"row": 1, "column": 1},
    })
    message = finding_to_outbox(finding, "run-123")
    assert message.topic == "findings.created"
    payload = json.loads(message.payload)
    assert payload["rule_id"] == "E701"
    assert payload["file_path"] == "app.py"
    assert payload["line_number"] == 1


def test_normalise_and_publish() -> None:
    diagnostics = [
        {"code": "E701", "severity": "error", "message": "test1", "relative_path": "app.py", "location": {"row": 1, "column": 1}},
        {"code": "E702", "severity": "warning", "message": "test2", "relative_path": "app.py", "location": {"row": 2, "column": 1}},
    ]
    messages = normalise_and_publish(diagnostics, "run-123", normalise_ruff)
    assert len(messages) == 2
    assert messages[0].topic == "findings.created"
    assert messages[1].topic == "findings.created"

