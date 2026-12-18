from __future__ import annotations

from dataclasses import dataclass
from typing import List

from tree_sitter import Language, Parser
from tree_sitter_python import language as python_language


@dataclass(frozen=True, slots=True)
class PythonSymbol:
    path: str
    name: str
    qualified_name: str
    kind: str  # "class" or "function"
    start_row: int
    start_col: int
    end_row: int
    end_col: int

    @property
    def location(self) -> tuple[int, int, int, int]:
        return self.start_row, self.start_col, self.end_row, self.end_col


_parser: Parser | None = None


def _get_parser() -> Parser:
    global _parser
    if _parser is None:
        _parser = Parser(Language(python_language()))
    return _parser


def extract_python_symbols(source: bytes, path: str) -> List[PythonSymbol]:
    parser = _get_parser()
    tree = parser.parse(source)
    symbols: List[PythonSymbol] = []

    def visit(node, prefix: str) -> None:
        for child in node.children:
            if child.type not in ("class_definition", "function_definition"):
                continue
            name_node = child.child_by_field_name("name")
            if name_node is None:
                continue
            name = name_node.text.decode("utf-8", errors="replace")
            qualified = f"{prefix}.{name}" if prefix else name
            kind = "class" if child.type == "class_definition" else "function"
            symbols.append(
                PythonSymbol(
                    path=path,
                    name=name,
                    qualified_name=qualified,
                    kind=kind,
                    start_row=child.start_point.row,
                    start_col=child.start_point.column,
                    end_row=child.end_point.row,
                    end_col=child.end_point.column,
                )
            )
            for sub in child.children:
                if sub.type == "block":
                    visit(sub, qualified)
    visit(tree.root_node, "")
    return symbols


def extract_file_symbols(source: bytes, path: str) -> List[PythonSymbol]:
    return extract_python_symbols(source, path)
