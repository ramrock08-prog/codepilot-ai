from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_FILES = 10_000
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}


class SnapshotIngestError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str
    content: bytes
    size_bytes: int
    blob_hash: str
    language: str | None
    line_count: int
    is_binary: bool


@dataclass(frozen=True, slots=True)
class SnapshotBundle:
    root: str
    content_hash: str
    size_bytes: int
    file_count: int
    files: tuple[SourceFile, ...]


def build_snapshot(root: str | Path) -> SnapshotBundle:
    base = Path(root).resolve()
    if not base.is_dir():
        raise SnapshotIngestError(f"not a directory: {base}")

    files: list[SourceFile] = []
    total = 0
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS and not name.startswith(".git"))
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(base).as_posix()
            try:
                content = path.read_bytes()
            except OSError as exc:
                raise SnapshotIngestError(f"cannot read {rel}: {exc}") from exc
            size = len(content)
            total += size
            if size > MAX_FILE_BYTES:
                raise SnapshotIngestError(f"file too large: {rel} ({size} bytes)")
            if total > MAX_TOTAL_BYTES:
                raise SnapshotIngestError("snapshot exceeds total size limit")
            if len(files) >= MAX_FILES:
                raise SnapshotIngestError("snapshot exceeds file count limit")
            files.append(
                SourceFile(
                    path=rel,
                    content=content,
                    size_bytes=size,
                    blob_hash=hashlib.sha256(content).hexdigest(),
                    language=_language(rel),
                    line_count=_line_count(content),
                    is_binary=b"\x00" in content,
                )
            )

    files.sort(key=lambda item: item.path)
    digest = hashlib.sha256()
    for item in files:
        digest.update(item.path.encode())
        digest.update(b"\0")
        digest.update(item.blob_hash.encode())
        digest.update(b"\n")
    return SnapshotBundle(
        root=str(base),
        content_hash=digest.hexdigest(),
        size_bytes=total,
        file_count=len(files),
        files=tuple(files),
    )


def _line_count(content: bytes) -> int:
    if not content:
        return 0
    lines = content.count(b"\n")
    if not content.endswith(b"\n"):
        lines += 1
    return lines


def _language(path: str) -> str | None:
    suffix = Path(path).suffix.lower()
    return {
        ".py": "python",
        ".js": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".go": "go",
        ".rs": "rust",
        ".java": "java",
        ".md": "markdown",
        ".json": "json",
        ".yaml": "yaml",
        ".yml": "yaml",
    }.get(suffix)
