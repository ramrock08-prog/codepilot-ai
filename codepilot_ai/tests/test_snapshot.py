import hashlib
from pathlib import Path

import pytest

from codepilot_ai.domain.snapshot import SnapshotIngestError, build_snapshot


def test_build_snapshot_collects_files(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("x = 1\n")
    (tmp_path / "lib" / "helper.py").parent.mkdir()
    (tmp_path / "lib" / "helper.py").write_text("y = 2\n")

    bundle = build_snapshot(tmp_path)

    assert bundle.file_count == 2
    assert bundle.size_bytes > 0
    paths = [item.path for item in bundle.files]
    assert paths == ["app.py", "lib/helper.py"]
    by_path = {item.path: item for item in bundle.files}
    assert by_path["app.py"].blob_hash == hashlib.sha256(by_path["app.py"].content).hexdigest()
    assert by_path["app.py"].line_count == 1
    assert by_path["app.py"].language == "python"


def test_build_snapshot_deterministic_content_hash(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n")

    first = build_snapshot(tmp_path)
    second = build_snapshot(tmp_path)

    assert first.content_hash == second.content_hash


def test_build_snapshot_rejects_missing_root() -> None:
    with pytest.raises(SnapshotIngestError):
        build_snapshot("/definitely/not/a/dir")


def test_build_snapshot_skips_common_directories(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("x\n")
    (tmp_path / "a.py").write_text("x\n")

    bundle = build_snapshot(tmp_path)

    assert [item.path for item in bundle.files] == ["a.py"]
