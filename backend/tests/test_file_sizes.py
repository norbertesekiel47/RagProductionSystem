"""No source file is too long to read in one go."""

from pathlib import Path

import pytest

from app.evals.readme import ROOT

LONGEST = 400
KINDS = {".py", ".ts", ".tsx", ".css"}


def too_long(folder: Path) -> list[str]:
    files = [path for path in folder.rglob("*") if path.suffix in KINDS]
    assert files, f"nothing to count in {folder}"
    return [path.name for path in files if len(path.read_text().splitlines()) > LONGEST]


@pytest.mark.parametrize("folder", ["backend/app", "frontend/app"])
def test_every_source_file_is_short(folder: str) -> None:
    assert too_long(ROOT / folder) == []


def test_a_long_file_is_noticed(tmp_path: Path) -> None:
    (tmp_path / "long.css").write_text("a {}\n" * (LONGEST + 1))
    (tmp_path / "short.css").write_text("a {}\n" * LONGEST)
    assert too_long(tmp_path) == ["long.css"]
