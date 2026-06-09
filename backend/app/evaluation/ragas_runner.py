"""Ragas integration for evaluating the RAG pipeline against golden examples."""

from __future__ import annotations

import asyncio
import uuid
import warnings
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from datasets import Dataset  # type: ignore[import-untyped]
from ragas.metrics import (
    answer_relevancy,
    context_precision,
    context_recall,
    faithfulness,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.golden_example import GoldenExample

# Suppress ragas deprecation warnings about import paths
warnings.filterwarnings("ignore", category=DeprecationWarning, module="ragas")

logger = structlog.get_logger(__name__)

DEFAULT_METRICS = [faithfulness, answer_relevancy, context_precision, context_recall]


def _run_ragas_sync(dataset: Any, used_metrics: list[Any]) -> Any:
    """Run ragas evaluation in a thread with a fresh standard event loop.

    Ragas uses nested asyncio which conflicts with uvicorn's uvloop.
    Isolating in a new thread with a plain asyncio loop avoids the conflict.
    """
    import asyncio as _asyncio  # noqa: PLC0415
    import os  # noqa: PLC0415

    from ragas import evaluate as _ragas_evaluate  # noqa: PLC0415
    from ragas.embeddings import embedding_factory as _embedding_factory  # noqa: PLC0415

    from app.config import settings as _settings  # noqa: PLC0415

    # Ragas (via langchain_openai) reads OPENAI_API_KEY from the environment.
    # Ensure it is set in this thread before evaluation starts.
    if _settings.OPENAI_API_KEY:
        os.environ.setdefault("OPENAI_API_KEY", _settings.OPENAI_API_KEY)

    # Ragas 0.4.3 modern OpenAIEmbeddings lacks embed_query/embed_documents,
    # which metrics call directly. Patch the returned instance with legacy aliases.
    _embeddings = _embedding_factory()  # type: ignore[no-untyped-call]
    if not hasattr(_embeddings, "embed_query"):
        _embeddings.embed_query = _embeddings.embed_text
    if not hasattr(_embeddings, "embed_documents"):
        _embeddings.embed_documents = _embeddings.embed_texts

    loop = _asyncio.new_event_loop()
    _asyncio.set_event_loop(loop)
    try:
        return _ragas_evaluate(
            dataset=dataset,
            metrics=used_metrics,
            embeddings=_embeddings,
            raise_exceptions=False,
            show_progress=False,
        )
    finally:
        loop.close()


async def run_ragas(
    session: AsyncSession,
    query_runner: Callable[[str], Awaitable[dict[str, Any]]],
    metrics: list[Any] | None = None,
) -> dict[str, Any]:
    """Run Ragas evaluation over all golden examples.

    query_runner: async callable taking a query string and returning
        {"answer": str, "contexts": list[str]}
    """
    result = await session.execute(select(GoldenExample))
    examples = list(result.scalars().all())

    if not examples:
        raise ValueError("No golden examples available for evaluation")

    used_metrics = metrics or DEFAULT_METRICS

    questions: list[str] = []
    answers: list[str] = []
    contexts_list: list[list[str]] = []
    ground_truths: list[str] = []

    for example in examples:
        try:
            run_result = await query_runner(example.query)
        except Exception as exc:
            logger.warning("ragas_query_runner_failed", query=example.query, error=str(exc))
            continue

        questions.append(example.query)
        answers.append(run_result.get("answer", ""))
        contexts_list.append(run_result.get("contexts", []))
        ground_truths.append(example.expected_answer)

    n = len(questions)
    if n == 0:
        raise ValueError("All golden-example queries failed; no samples to evaluate")

    dataset = Dataset.from_dict({
        "question": questions,
        "answer": answers,
        "contexts": contexts_list,
        "ground_truth": ground_truths,
    })

    eval_result = await asyncio.get_event_loop().run_in_executor(
        None, _run_ragas_sync, dataset, used_metrics
    )

    # _run_ragas_sync returns EvaluationResult (return_executor=False)
    from ragas import EvaluationResult as RagasEvaluationResult  # noqa: PLC0415
    if not isinstance(eval_result, RagasEvaluationResult):
        raise RuntimeError("Ragas evaluation returned unexpected type")

    scores = eval_result.to_pandas()
    run_id = str(getattr(eval_result, "run_id", uuid.uuid4()))

    def _avg(col: str) -> float:
        vals = [float(v) for v in scores[col] if v is not None and not (isinstance(v, float) and v != v)]  # noqa: PLR0124
        if not vals:
            return 0.0
        return round(sum(vals) / len(vals), 4)

    return {
        "faithfulness": _avg("faithfulness"),
        "answer_relevance": _avg("answer_relevancy"),
        "context_precision": _avg("context_precision"),
        "context_recall": _avg("context_recall"),
        "run_id": run_id,
        "samples": n,
    }
