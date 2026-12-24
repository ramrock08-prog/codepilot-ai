from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SARIF_VERSION = "2.1.0"

_LEVEL_TO_SEVERITY = {
    "ERROR": "HIGH",
    "HIGH": "HIGH",
    "WARNING": "MEDIUM",
    "MEDIUM": "MEDIUM",
    "NOTE": "LOW",
    "LOW": "LOW",
}


def _bandit_executable() -> str:
    exe = shutil.which("bandit")
    if exe is None:
        candidate = Path(sys.executable).parent / ("bandit.exe" if sys.platform == "win32" else "bandit")
        if candidate.exists():
            return str(candidate)
        raise RuntimeError("bandit executable not found on PATH")
    return exe


def _relative_path(filename: str, root: str) -> Optional[str]:
    """Return the path relative to root, or None if outside root."""
    if not filename:
        return None
    if filename.startswith("file://"):
        filename = filename[len("file://") :]
    path = Path(filename)
    if not path.is_absolute():
        path = Path(root) / path
    try:
        return path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def run_bandit(paths: List[str]) -> List[Dict[str, Any]]:
    """Run Bandit with JSON output and return the raw result list.

    Bandit releases are not consistent about SARIF support, so we consume its
    stable JSON report and normalise it to SARIF ourselves.
    """
    if not paths:
        return []
    exe = _bandit_executable()
    proc = subprocess.run(
        [exe, "-q", "-f", "json", *paths],
        capture_output=True,
        text=True,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"bandit failed: {proc.stderr}")
    text = proc.stdout.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict) and "results" in data:
        return data.get("results", [])
    if isinstance(data, dict) and "runs" in data and data["runs"]:
        return data["runs"][0].get("results", [])
    return []


def _sarif_rule(diag: Dict[str, Any]) -> Dict[str, Any]:
    rule_id = diag.get("rule_id") or "unknown"
    description = diag.get("description") or ""
    return {
        "id": rule_id,
        "shortDescription": {"text": description},
        "fullDescription": {"text": description},
        "help": {"text": description},
    }


def normalize_bandit_diagnostics(
    diagnostics: List[Dict[str, Any]], root: str
) -> List[Dict[str, Any]]:
    """Normalise SARIF Bandit results, deduplicate and reject paths outside root."""
    seen: set[tuple[Any, ...]] = set()
    normalized: List[Dict[str, Any]] = []
    for diag in diagnostics:
        if "locations" in diag:
            # SARIF result shape.
            locations = diag.get("locations") or [{}]
            physical = locations[0].get("physicalLocation", {}) if locations else {}
            uri = physical.get("artifactLocation", {}).get("uri", "")
            rel = _relative_path(str(uri), root)
            region = physical.get("region", {})
            rule_id = str(diag.get("ruleId") or "unknown")
            raw_level = str(diag.get("level") or "warning").upper()
            message = diag.get("message")
            if isinstance(message, dict):
                description = str(message.get("text") or "")
            else:
                description = str(message or "")
            line_number = int(region.get("startLine") or 1)
            column_number = int(region.get("startColumn") or 1)
        else:
            # Raw Bandit JSON report shape.
            rel = _relative_path(str(diag.get("filename") or ""), root)
            rule_id = str(diag.get("test_id") or "unknown")
            raw_level = str(diag.get("issue_severity") or "warning").upper()
            description = str(diag.get("issue_text") or diag.get("description") or "")
            line_number = int(diag.get("line_number") or 1)
            column_number = int(diag.get("col_offset") or 0) + 1
        if rel is None:
            continue
        severity = _LEVEL_TO_SEVERITY.get(raw_level, "MEDIUM")
        key = (rel, rule_id, line_number, column_number)
        if key in seen:
            continue
        seen.add(key)
        normalized.append(
            {
                "rule_id": rule_id,
                "severity": severity,
                "level": severity.lower(),
                "description": description,
                "relative_path": rel,
                "line_number": line_number,
                "column_number": column_number,
            }
        )
    return normalized


def to_sarif_bandit(diagnostics: List[Dict[str, Any]], root: str) -> Dict[str, Any]:
    """Convert normalised Bandit diagnostics to a SARIF 2.1.0 document."""
    results = []
    rules_by_id: Dict[str, Dict[str, Any]] = {}
    for diag in diagnostics:
        rule_id = str(diag.get("rule_id") or "unknown")
        rules_by_id.setdefault(rule_id, _sarif_rule(diag))
        results.append(
            {
                "ruleId": rule_id,
                "level": str(diag.get("level") or "warning").lower(),
                "message": {"text": diag.get("description") or ""},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": diag.get("relative_path", "")},
                            "region": {
                                "startLine": int(diag.get("line_number") or 1),
                                "startColumn": int(diag.get("column_number") or 1),
                            },
                        }
                    }
                ],
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": SARIF_VERSION,
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "bandit",
                        "informationUri": "https://bandit.readthedocs.io/",
                        "rules": list(rules_by_id.values()),
                    }
                },
                "results": results,
            }
        ],
    }


def bandit_to_sarif(paths: List[str], root: str) -> Dict[str, Any]:
    raw = run_bandit(paths)
    normalized = normalize_bandit_diagnostics(raw, root)
    return to_sarif_bandit(normalized, root)
