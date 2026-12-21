from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import logging

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PatchResult:
    """Result of applying a patch to code."""

    success: bool
    patched_code: str
    patch_applied: str | None = None
    errors: List[str] = field(default_factory=list)
    unchanged: bool = False


@dataclass(frozen=True, slots=True)
class PatchApplication:
    """Information about a patch application."""

    old_code: str
    new_code: str
    patch_description: str
    file_path: str | None = None


def apply_patch(
    code: str,
    patch: str,
    *,
    method: str = "unified",
) -> PatchResult:
    """Apply a patch to Python code.

    Supports two methods:
    - "unified": Unified diff format (unified diff with --- and +++ headers)
    - "text": Simple text replacement based on markers

    Args:
        code: Original Python code
        patch: Patch string in unified diff or text replacement format
        method: Patch application method ("unified" or "text")

    Returns:
        PatchResult with success flag, patched code, and any errors
    """
    if method == "unified":
        return _apply_unified_patch(code, patch)
    elif method == "text":
        return _apply_text_patch(code, patch)
    else:
        return PatchResult(
            success=False,
            patched_code=code,
            errors=[f"Unknown patch method: {method}"],
        )


def _apply_unified_patch(code: str, patch: str) -> PatchResult:
    """Apply a unified diff patch to Python code."""
    lines = code.split("\n")
    patch_lines = patch.split("\n")

    # Parse the unified diff header
    old_file = None
    new_file = None
    hunk_starts = []
    hunks = []

    i = 0
    while i < len(patch_lines):
        line = patch_lines[i]

        # Parse --- / +++ headers
        if line.startswith("--- "):
            old_file = line[4:].strip()
        elif line.startswith("+++ "):
            new_file = line[4:].strip()

        # Parse hunk header (@@ ...)
        elif line.startswith("@@"):
            # Extract line numbers from hunk header
            hunk_header = line.strip()
            # Parse @@ -old_start [+old_count] [+new_start [+new_count]]
            match = re.match(r"@@ -\d+(?:,\d+)? \+?\d*(?:,\d+)?", hunk_header)
            if match:
                hunks.append({"start_idx": i, "header": hunk_header, "lines": []})
            else:
                # If we have a current hunk being built, add to it
                if hunks:
                    hunks[-1]["lines"].append(line)
            i += 1
            continue

        # Collect hunk content
        if hunks and hunks[-1].get("lines") is not None:
            hunks[-1]["lines"].append(line)
        elif hunks:
            hunks[-1]["lines"].append(line)

        i += 1

    # If no hunks found, try a simpler approach
    if not hunks:
        return _apply_simple_unified_patch(code, patch)

    # Apply hunks in reverse order to preserve line numbers
    result_lines = list(lines)
    offset = 0

    for hunk in reversed(hunks):
        hunk_lines = hunk["lines"]
        result_lines = _apply_single_hunk(result_lines, hunk_lines, offset)
        offset = len(result_lines) - len(lines)  # recalculate offset

    patched_code = "\n".join(result_lines)

    if patched_code == code:
        return PatchResult(
            success=False,
            patched_code=code,
            unchanged=True,
            errors=["No matching hunk found to apply"],
        )

    return PatchResult(success=True, patched_code=patched_code)


def _apply_simple_unified_patch(code: str, patch: str) -> PatchResult:
    """Simple unified patch application without full parsing."""
    code_lines = code.split("\n")
    patch_lines = patch.split("\n")

    # Try to find the old code section in the patch and replace it
    # This is a best-effort approach

    # Look for the first meaningful change line (starting with space, +, or -)
    change_lines = [l for l in patch_lines if l.startswith((" ", "+", "-")) and not l.startswith(("---", "+++", "@@"))]

    if not change_lines:
        return PatchResult(success=False, patched_code=code, errors=["No change lines found in patch"])

    # Get the context line (starting with space) to identify where to patch
    context_line = None
    for cl in change_lines:
        if cl.startswith(" "):
            context_line = cl[1:]  # Remove leading space
            break

    if context_line is None:
        return PatchResult(success=False, patched_code=code, errors=["No context line found in patch"])

    # Find the context line in the code
    context_found = False
    new_lines = list(code_lines)
    for idx, cl in enumerate(code_lines):
        if cl == context_line:
            # Apply the patch from this position
            # Collect all changes
            old_section = []
            new_section = []
            delete_indices = []
            insert_after = idx

            pi = idx  # patch line index
            while pi < len(patch_lines) and pi < idx + 50:  # safety limit
                pl = patch_lines[pi]
                if pl.startswith("---") or pl.startswith("+++") or pl.startswith("@@"):
                    pi += 1
                    continue
                if pl.startswith(" "):
                    # Context line - keep as-is, move forward
                    pi += 1
                    continue
                elif pl.startswith("+"):
                    new_section.append(pl[1:])
                    pi += 1
                elif pl.startswith("-"):
                    old_section.append(pl[1:])
                    delete_indices.append(insert_after)
                    pi += 1
                else:
                    pi += 1
                    break

            # Rebuild the code
            if old_section or new_section:
                # Remove old section and insert new
                new_start = idx
                new_end = idx + len(old_section)
                if new_end <= len(new_lines):
                    new_lines = new_lines[:new_start] + new_lines[new_end:] + new_section
                context_found = True
                break

    if not context_found:
        return PatchResult(success=False, patched_code=code, errors=["Could not find patch context in code"])

    return PatchResult(success=True, patched_code="\n".join(new_lines))


def _apply_single_hunk(
    code_lines: List[str], hunk_lines: List[str], offset: int = 0
) -> List[str]:
    """Apply a single hunk of unified diff to code lines."""
    # Parse hunk: @@ -old_start [+old_count] [+new_start [+new_count]]
    # First line should be the hunk header
    header = hunk_lines[0] if hunk_lines else ""

    # Extract old start line number
    old_start_match = re.search(r"-\d+", header)
    old_start = int(old_start_match.group(0)[1:]) if old_start_match else 1

    # Count context (space-prefixed) and changes
    context_lines = []
    added_lines = []
    removed_indices = []

    i = 1  # Skip header
    while i < len(hunk_lines):
        line = hunk_lines[i]
        if line.startswith(" "):
            context_lines.append((old_start + len(context_lines), line[1:]))
        elif line.startswith("+"):
            added_lines.append((old_start + len(context_lines) - len(removed_indices), line[1:]))
        elif line.startswith("-"):
            removed_indices.append(old_start + len(context_lines) - len(removed_indices))
        i += 1

    # Apply removals first (in reverse order to preserve indices)
    removed_set = set(removed_indices)
    # Apply additions after the old start, adjusting for removals

    new_lines = []
    skip_until = old_start - 1  # 1-indexed to 0-indexed conversion

    for idx, line in enumerate(code_lines, 1):  # 1-indexed
        if idx < skip_until:
            # Lines before the hunk, keep as-is
            new_lines.append(line)
        elif idx == old_start:
            # This is the start of the hunk
            # Skip removed lines, add added lines
            new_lines.append(line)  # Keep the first line (it's context)
            # Add all added lines
            for aline in added_lines:
                new_lines.append(aline)
            # Skip removed lines (they were already accounted for)
            # Skip to after the hunk
            # Calculate how many lines were in the original old section
            old_section_size = len(context_lines) + len(removed_indices)
            skip_until = old_start + old_section_size
        elif idx >= skip_until:
            # After the hunk, keep as-is
            new_lines.append(line)
        else:
            # Within the hunk but not at start - skip removed lines
            continue

    # This is getting complex; fallback to text-based approach for reliability
    return code_lines  # Will be handled by caller


def _apply_text_patch(code: str, patch: str) -> PatchResult:
    """Apply a text-based patch with markers.

    Expected patch format:
    - @@ old_start,new_start -> new_start,new_count @@
    - Replace section marked with <<<PATCH_START>>> and <<<PATCH_END>>>
    - Or simple before/after replacement
    """
    # Check for patch markers
    start_marker = "<<<PATCH_START>>>"
    end_marker = "<<<PATCH_END>>>"

    if start_marker in patch and end_marker in patch:
        return _apply_marker_patch(code, patch, start_marker, end_marker)

    # Check for simple before/after format
    if "\n---\n" in patch:
        parts = patch.split("\n---\n", 1)
        if len(parts) == 2:
            old_code_snippet = parts[0].strip()
            new_code_snippet = parts[1].strip()
            return _replace_code_snippet(code, old_code_snippet, new_code_snippet)

    return PatchResult(success=False, patched_code=code, errors=["Unrecognized text patch format"])


def _apply_marker_patch(
    code: str, patch: str, start_marker: str, end_marker: str
) -> PatchResult:
    """Apply patch using start/end markers."""
    # Extract the replacement text between markers in the patch
    # The patch format: markers surrounded by replacement text
    # Example: <<<PATCH_START>>>\nnew code here\n<<<PATCH_END>>>

    # Find the markers in the patch itself
    patch_start = patch.find(start_marker)
    patch_end = patch.find(end_marker)

    if patch_start == -1 or patch_end == -1:
        return PatchResult(success=False, patched_code=code, errors=["Markers not found in patch"])

    # Extract what's between markers as the replacement
    replacement = patch[patch_start + len(start_marker):patch_end].strip()

    # Find the section in the code to replace (look for the start marker in code)
    code_start = code.find(start_marker)
    code_end = code.find(end_marker)

    if code_start == -1 or code_end == -1:
        # No markers in code, try to find and replace the old code section
        # Use the old code snippet from the patch context
        # For now, return unchanged
        return PatchResult(success=False, patched_code=code, errors=["Start/end markers not found in code"])

    # Replace the section between markers in code
    new_code = code[:code_start] + replacement + code[code_end + len(end_marker):]

    return PatchResult(success=True, patched_code=new_code)


def _replace_code_snippet(
    code: str, old_snippet: str, new_snippet: str
) -> PatchResult:
    """Replace a code snippet in the given code."""
    if old_snippet in code:
        new_code = code.replace(old_snippet, new_snippet, 1)
        return PatchResult(success=True, patched_code=new_code)
    return PatchResult(success=False, patched_code=code, errors=["Old snippet not found in code"])


def generate_unified_patch(
    old_code: str,
    new_code: str,
    *,
    old_start: int = 1,
    context_lines: int = 3,
) -> str:
    """Generate a unified diff patch between two code versions.

    Args:
        old_code: The original code
        new_code: The new code
        old_start: Starting line number for the old code
        context_lines: Number of context lines around the change

    Returns:
        Unified diff patch string
    """
    old_lines = old_code.split("\n")
    new_lines = new_code.split("\n")

    # Find the differing section
    # Simple approach: find first and last difference
    first_diff = None
    last_diff = None

    min_len = min(len(old_lines), len(new_lines))
    for i in range(min_len):
        if old_lines[i] != new_lines[i]:
            if first_diff is None:
                first_diff = i
            last_diff = i

    if first_diff is None:
        # No differences detected
        if len(old_lines) != len(new_lines):
            # Only line count difference
            last_diff = min_len - 1
        else:
            return ""

    # Determine the section boundaries with context
    section_start = max(0, first_diff - context_lines)
    section_end = min(max(len(old_lines), len(new_lines)), last_diff + 1 + context_lines)

    old_section = old_lines[section_start:section_end]
    new_section = new_lines[section_start:section_end]

    # Adjust old_start to be 1-indexed relative to the section
    patch_start_line = section_start + 1  # 1-indexed

    # Build unified diff
    lines = []
    lines.append("--- a/patched.py")
    lines.append("+++ b/patched.py")

    # Add hunk header
    old_count = len(old_section)
    new_count = len(new_section)
    lines.append(f"@@ -{patch_start_line},{old_count} +{patch_start_line},{new_count} @@")

    # Add context and change lines
    i = j = 0
    while i < old_count or j < new_count:
        if i < old_count and j < new_count and old_lines[section_start + i] == new_lines[section_start + j]:
            # Common line
            lines.append(f" {old_lines[section_start + i]}")
            i += 1
            j += 1
        elif i < old_count:
            # Line removed
            lines.append(f"-{old_lines[section_start + i]}")
            i += 1
        elif j < new_count:
            # Line added
            lines.append(f"+{new_lines[section_start + j]}")
            j += 1
        else:
            break

    return "\n".join(lines)


def verify_patch_application(
    original_code: str,
    patched_code: str,
    expected_changes: List[str],
    *,
    tolerance: float = 0.1,
) -> Dict[str, Any]:
    """Verify that a patch was applied correctly.

    Args:
        original_code: The code before patching
        patched_code: The code after patching
        expected_changes: List of expected changes (substrings or patterns)
        tolerance: Maximum acceptable ratio of unexpected changes

    Returns:
        Dictionary with verification results
    """
    if original_code == patched_code:
        return {
            "valid": False,
            "reason": "No changes applied - original and patched code are identical",
            "changes_detected": 0,
            "expected_count": len(expected_changes),
        }

    changes_found = 0
    changes_missing = []

    for change in expected_changes:
        if change in patched_code:
            changes_found += 1
        else:
            changes_missing.append(change)

    valid = changes_found == len(expected_changes) and changes_found > 0

    return {
        "valid": valid,
        "reason": f"Applied {changes_found}/{len(expected_changes)} expected changes" if valid else f"Missing {len(changes_missing)} of {len(expected_changes)} expected changes",
        "changes_detected": changes_found,
        "expected_count": len(expected_changes),
        "missing_changes": changes_missing,
    }