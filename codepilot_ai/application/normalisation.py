from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from codepilot_ai.infrastructure.models import Finding, OutboxMessage


@dataclass(frozen=True, slots=True)
class NormalisedFinding:
    rule_id: str
    severity: str
    title: str
    description: str
    file_path: str
    line_number: int
    column_number: int
    confidence: Optional[str] = None
    finding_id: Optional[str] = None


def normalise_ruff(diag: Dict[str, Any]) -> NormalisedFinding:
    """Convert a Ruff diagnostic to a NormalisedFinding."""
    location = diag.get("location", {})
    end_location = diag.get("end_location", {})
    return NormalisedFinding(
        rule_id=diag.get("code") or "unknown",
        severity=diag.get("severity", "error"),
        title=diag.get("message") or "",
        description=diag.get("message") or "",
        file_path=diag.get("relative_path", ""),
        line_number=location.get("row", 1),
        column_number=location.get("column", 1),
        confidence=None,
        finding_id=None,
    )


def normalise_bandit(diag: Dict[str, Any]) -> NormalisedFinding:
    """Convert a Bandit diagnostic to a NormalisedFinding."""
    location = diag.get("locations", [{}])[0].get("physicalLocation", {})
    region = location.get("region", {})
    return NormalisedFinding(
        rule_id=diag.get("test_id") or "unknown",
        severity=diag.get("issue_severity", "medium").upper() or "WARNING",
        title=diag.get("description") or "",
        description=diag.get("description") or "",
        file_path=diag.get("relative_path", ""),
        line_number=region.get("start_line", 1),
        column_number=region.get("start_column", 1) or location.get("start_column", 1),
    )


def finding_to_outbox(finding: NormalisedFinding, run_id: str) -> OutboxMessage:
    """Convert a NormalisedFinding to an OutboxMessage for publishing."""
    payload = json.dumps(
        {
            "rule_id": finding.rule_id,
            "severity": finding.severity,
            "title": finding.title,
            "description": finding.description,
            "file_path": finding.file_path,
            "line_number": finding.line_number,
            "column_number": finding.column_number,
            "finding_id": finding.finding_id or "",
        }
    )
    return OutboxMessage(
        topic="findings.created",
        payload=payload,
    )


def normalise_and_publish(
    diagnostics: List[Dict[str, Any]],
    run_id: str,
    normalise_fn,
) -> List[OutboxMessage]:
    """Normalise a list of diagnostics and return OutboxMessage entries."""
    messages: List[OutboxMessage] = []
    for diag in diagnostics:
        normalized = normalise_fn(diag)
        message = finding_to_outbox(normalized, run_id)
        messages.append(message)
    return messages
