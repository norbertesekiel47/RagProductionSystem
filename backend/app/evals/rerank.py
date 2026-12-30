"""A small cross-encoder that reads the question and a passage together. Only the ablation uses it: on
these questions it made search worse, so the app does not ship it. Needs `uv sync --group ablation`."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.core.settings import ROOT


class Reranker(Protocol):
    async def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class CrossEncoder:
    def __init__(self, name: str) -> None:
        self._name = name
        self._model: TextCrossEncoder | None = None
        # One thread: the model already uses every core for one batch.
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="rerank")

    def _score(self, query: str, passages: list[str]) -> list[float]:
        if self._model is None:
            self._model = TextCrossEncoder(self._name, cache_dir=str(ROOT / ".cache" / "models"))
        return [float(score) for score in self._model.rerank(query, passages, batch_size=16)]

    async def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return await asyncio.get_running_loop().run_in_executor(self._thread, self._score, query, list(passages))
