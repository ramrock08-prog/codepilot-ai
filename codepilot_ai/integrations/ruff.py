from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SARIF_VERSION = "2.1.0"


def _ruff_executable() -> str:
    exe = shutil.which("ruff")
    if exe is None:
        candidate = Path(sys.executable).parent / ("ruff.exe" if sys.platform == "win32" else "ruff")
        if candidate.exists():
            return str(candidate)
        raise RuntimeError("ruff executable not found on PATH")
    return exe


def run_ruff(paths: list[str]) -> list[dict[str, Any]]:
    """Run Ruff in JSON mode and return the raw diagnostic list."""
    if not paths:
        return []
    exe = _ruff_executable()
    proc = subprocess.run(
        [exe, "check", "--output-format", "json", *paths],
        capture_output=True,
        text=True,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"ruff failed: {proc.stderr}")
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        data = data.get("diagnostics", [])
    return data if isinstance(data, list) else []


def _relative_path(filename: str, root: str) -> str | None:
    """Return the path relative to root, or None if outside root."""
    path = Path(filename)
    try:
        return path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def normalize_diagnostics(diagnostics: list[dict[str, Any]], root: str) -> list[dict[str, Any]]:
    """Deduplicate diagnostics and reject paths outside root."""
    seen = set()
    normalized: list[dict[str, Any]] = []
    for diag in diagnostics:
        filename = diag.get("filename")
        if filename is None:
            continue
        rel = _relative_path(filename, root)
        if rel is None:
            continue
        key = (rel, diag.get("code"), diag.get("location", {}).get("row"), diag.get("location", {}).get("column"))
        if key in seen:
            continue
        seen.add(key)
        item = dict(diag)
        item["relative_path"] = rel
        normalized.append(item)
    return normalized


def _sarif_rule(diag: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": diag.get("code") or "unknown",
        "shortDescription": {"text": diag.get("message") or ""},
        "fullDescription": {"text": diag.get("message") or ""},
        "help": {"text": diag.get("message") or ""},
    }


def to_sarif(diagnostics: list[dict[str, Any]], root: str) -> dict[str, Any]:
    """Convert normalized Ruff diagnostics to a SARIF 2.1.0 document."""
    results = []
    rules_by_id: dict[str, dict[str, Any]] = {}
    for diag in diagnostics:
        rule_id = diag.get("code") or "unknown"
        rules_by_id.setdefault(rule_id, _sarif_rule(diag))
        loc = diag.get("location", {})
        end_loc = diag.get("end_location", {})
        rel = diag.get("relative_path", "")
        results.append(
            {
                "ruleId": rule_id,
                "level": diag.get("severity", "error"),
                "message": {"text": diag.get("message") or ""},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": rel},
                            "region": {
                                "startLine": loc.get("row", 1),
                                "startColumn": loc.get("column", 1),
                                "endLine": end_loc.get("row", loc.get("row", 1)),
                                "endColumn": end_loc.get("column", loc.get("column", 1)),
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
                        "name": "ruff",
                        "informationUri": "https://docs.astral.sh/ruff/",
                        "rules": list(rules_by_id.values()),
                    }
                },
                "results": results,
            }
        ],
    }


def ruff_to_sarif(paths: list[str], root: str) -> dict[str, Any]:
    raw = run_ruff(paths)
    normalized = normalize_diagnostics(raw, root)
    return to_sarif(normalized, root)
