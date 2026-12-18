from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

SARIF_VERSION = "2.1.0"


def _bandit_executable() -> str:
    exe = shutil.which("bandit")
    if exe is None:
        raise RuntimeError("bandit executable not found on PATH")
    return exe


def _relative_path(filename: str, root: str) -> Optional[str]:
    """Return the path relative to root, or None if outside root."""
    path = Path(filename)
    try:
        return path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def run_bandit(paths: List[str]) -> List[Dict[str, Any]]:
    """Run Bandit in SARIF output mode and return the raw result list."""
    if not paths:
        return []
    exe = _bandit_executable()
    proc = subprocess.run(
        [exe, "--format", "sarif", "--sample", "10", *paths],
        capture_output=True,
        text=True,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"bandit failed: {proc.stderr}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []
    # Bandit SARIF output structure: {"runs": [{"results": [...]}]}
    if isinstance(data, dict) and "runs" in data and data["runs"]:
        return data["runs"][0].get("results", [])
    return []


def _sarif_rule(bandit_test: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a Bandit test result to a SARIF rule object."""
    test_id = bandit_test.get("test_id") or "unknown"
    description = bandit_test.get("description") or ""
    # Map Bandit severity to SARIF level
    severity_map = {"LOW": "note", "MEDIUM": "warning", "HIGH": "error"}
    level = severity_map.get(bandit_test.get("issue_severity", "").upper(), "warning")
    return {
        "id": test_id,
        "shortDescription": {"text": description},
        "fullDescription": {"text": description},
        "help": {"text": description},
    }


def normalize_bandit_diagnostics(diagnostics: List[Dict[str, Any]], root: str) -> List[Dict[str, Any]]:
    """Deduplicate Bandit SARIF diagnostics and reject paths outside root."""
    seen = set()
    normalized: List[Dict[str, Any]] = []
    for diag in diagnostics:
        filename = diag.get("locations", [{}])[0].get("physicalLocation", {}).get("artifactLocation", "")
        if not filename:
            continue
        rel = _relative_path(filename, root)
        if rel is None:
            continue
        # Bandit locations have column as start_column and end_column
        loc = bandit_test.get("locations", [{}])[0].get("physicalLocation", {}).get("region", {})
        key = (rel, bandit_test.get("test_id"), diag.get("line_number"), loc.get("start_column", 1))
        if key in seen:
            continue
        seen.add(key)
        item = dict(bandit_test)
        item["relative_path"] = rel
        normalized.append(item)
    return normalized


def to_sarif_bandit(diagnostics: List[Dict[str, Any]], root: str) -> Dict[str, Any]:
    """Convert normalized Bandit diagnostics to a SARIF 2.1.0 document."""
    results = []
    rules_by_id: Dict[str, Dict[str, Any]] = {}
    for diag in diagnostics:
        rule_id = diag.get("test_id") or "unknown"
        rule = rules_by_id.setdefault(rule_id, _sarif_rule(diag))
        loc = diag.get("locations", [{}])[0].get("physicalLocation", {})
        end_loc = diag.get("locations", [{}])[0].get("physicalLocation", {}).get("region", {})
        rel = diag.get("relative_path", "")
        results.append(
            {
                "ruleId": rule_id,
                "level": diag.get("issue_severity", "medium").upper(),
                "message": {"text": diag.get("description") or ""},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": rel},
                            "region": {
                                "startLine": loc.get("start_line", 1),
                                "startColumn": loc.get("start_column", 1),
                                "endLine": end_loc.get("end_line", loc.get("start_line", 1)),
                                "endColumn": end_loc.get("end_column", loc.get("start_column", 1)),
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
