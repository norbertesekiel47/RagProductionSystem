"""Evaluation and red-team results, read from the files that the evaluation commands write."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from app.api.deps import AdminDep, UserDep
from app.core.settings import ROOT

router = APIRouter()
RESULTS = ROOT / "evals" / "results"


def _read(name: str) -> Any:
    path = RESULTS / name
    return _parsed(path, path.stat().st_mtime_ns) if path.exists() else None


@lru_cache(maxsize=8)
def _parsed(path: Path, changed: int) -> Any:
    """Read once, and again when the file has changed. A new evaluation shows up without a restart."""
    return json.loads(path.read_text())


@router.get("/results")
async def results(user: UserDep) -> dict[str, Any]:
    """Scores only. Nothing here repeats a page."""
    return {
        "summary": _read("summary.json"),
        "redteam": _read("redteam.json"),
        "calibration": _read("calibration.json"),
    }


@router.get("/results/questions")
async def questions(user: AdminDep) -> dict[str, Any]:
    """Question by question, with answers that quote restricted pages. Only the admin can read every page."""
    return {"questions": _read("questions.json") or []}
