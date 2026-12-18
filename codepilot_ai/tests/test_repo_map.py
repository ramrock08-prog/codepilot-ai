from codepilot_ai.domain.repo_map import build_repo_map, search_symbols
from codepilot_ai.domain.snapshot import SourceFile


def test_build_repo_map_groups_by_top_level_directory() -> None:
    files = [
        SourceFile(
            path="app/main.py",
            content=b"def f():\n    pass\n",
            size_bytes=20,
            blob_hash="a" * 64,
            language="python",
            line_count=2,
            is_binary=False,
        ),
        SourceFile(
            path="lib/util.py",
            content=b"def g():\n    pass\n",
            size_bytes=20,
            blob_hash="b" * 64,
            language="python",
            line_count=2,
            is_binary=False,
        ),
        SourceFile(
            path="README.md",
            content=b"# hi\n",
            size_bytes=5,
            blob_hash="c" * 64,
            language="markdown",
            line_count=1,
            is_binary=False,
        ),
    ]

    repo_map = build_repo_map(files)

    assert set(repo_map.keys()) == {".", "app", "lib"}
    assert repo_map["app"].file_count == 1
    assert repo_map["app"].symbol_count == 1
    assert [s.name for s in repo_map["app"].symbols] == ["f"]
    assert repo_map["lib"].file_count == 1
    assert repo_map["lib"].symbol_count == 1


def test_search_symbols_matches_name_or_qualified_name() -> None:
    files = [
        SourceFile(
            path="app/main.py",
            content=b"def foo():\n    pass\n\nclass Bar:\n    def baz(self):\n        pass\n",
            size_bytes=50,
            blob_hash="a" * 64,
            language="python",
            line_count=5,
            is_binary=False,
        )
    ]

    matches = search_symbols(files, "Bar")
    assert [s.name for s in matches] == ["Bar"]
    assert matches[0].qualified_name == "Bar"

    matches2 = search_symbols(files, "baz")
    assert [s.name for s in matches2] == ["baz"]
    assert matches2[0].qualified_name == "Bar.baz"
