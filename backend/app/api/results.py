"""Evaluation and red-team results, read from the files that the evaluation commands write."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from app.api.deps import AdminDep, UserDep
from app.core.settings import ROOT

router = APIRouter()
RESULTS = ROOT / "evals" / "results"


@cache
def _read(name: str) -> Any:
    path: Path = RESULTS / name
    return json.loads(path.read_text()) if path.exists() else None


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
