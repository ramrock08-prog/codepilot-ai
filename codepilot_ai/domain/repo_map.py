from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence

from codepilot_ai.domain.python_symbols import PythonSymbol, extract_python_symbols
from codepilot_ai.domain.snapshot import SourceFile


@dataclass(slots=True)
class RepoInfo:
    directory: str
    file_count: int = 0
    symbol_count: int = 0
    symbols: List[PythonSymbol] = field(default_factory=list)


def build_repo_map(files: Sequence[SourceFile]) -> Dict[str, RepoInfo]:
    result: Dict[str, RepoInfo] = {}
    for item in files:
        directory = _top_level_directory(item.path)
        entry = result.setdefault(directory, RepoInfo(directory=directory))
        entry.file_count += 1
        if item.language == "python":
            symbols = extract_python_symbols(item.content, item.path)
            entry.symbols.extend(symbols)
            entry.symbol_count += len(symbols)
    return result


def search_symbols(files: Sequence[SourceFile], query: str) -> List[PythonSymbol]:
    matches: List[PythonSymbol] = []
    for item in files:
        if item.language != "python":
            continue
        for symbol in extract_python_symbols(item.content, item.path):
            if symbol.name.lower() == query.lower():
                matches.append(symbol)
    return matches


def _top_level_directory(path: str) -> str:
    parts = Path(path).parts
    if len(parts) <= 1:
        return "."
    return parts[0]
