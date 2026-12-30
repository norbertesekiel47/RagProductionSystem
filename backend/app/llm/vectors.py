"""Embeddings with a file cache. The cache for the bundled pages and questions is committed, so the
database can be seeded and retrieval can be tested with no API key."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from app.core.settings import ROOT, settings
from app.llm.model import Model, ModelError

BUNDLED = ROOT / "corpus" / "embeddings.npz"
Vector = NDArray[np.float32]


def key(text: str) -> str:
    name = f"{settings.embedding_model}/{settings.embedding_dimensions}/{text}"
    return hashlib.sha256(name.encode()).hexdigest()[:32]


def literal(vector: Vector) -> str:
    """The text form pgvector reads."""
    return "[" + ",".join(f"{value:.6g}" for value in vector.tolist()) + "]"


class Embedder:
    def __init__(self, model: Model | None, path: Path = BUNDLED) -> None:
        self._model = model
        self._path = path
        self._cache: dict[str, Vector] = {}
        if path.exists():
            with np.load(path) as stored:
                vectors = stored["vectors"].astype(np.float32)
                self._cache = dict(zip(stored["keys"].tolist(), vectors, strict=True))

    def cached(self, text: str) -> bool:
        return key(text) in self._cache

    async def embed(self, texts: Sequence[str], *, remember: bool = False) -> list[Vector]:
        """Vectors in the order given. Raises ModelError when one is missing and there is no model to ask."""
        missing = list(dict.fromkeys(text for text in texts if key(text) not in self._cache))
        fresh: dict[str, Vector] = {}
        if missing:
            if self._model is None:
                raise ModelError("no API key, and this text has no stored embedding")
            for text, values in zip(missing, await self._model.embed(missing), strict=True):
                fresh[key(text)] = np.asarray(values, dtype=np.float32)
        if remember:
            self._cache |= fresh
        return [self._cache[key(text)] if key(text) in self._cache else fresh[key(text)] for text in texts]

    def save(self, only: Sequence[str]) -> int:
        """Write the vectors for these texts, dropping any others, at half precision."""
        keys = sorted({key(text) for text in only})
        vectors = np.stack([self._cache[name] for name in keys]).astype(np.float16)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(self._path, keys=np.array(keys), vectors=vectors)
        return len(keys)
