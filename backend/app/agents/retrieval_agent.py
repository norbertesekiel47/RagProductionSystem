from __future__ import annotations

import asyncio
from typing import Any

import structlog

from app.agents.process_db import record_step
from app.retrieval.hybrid import hybrid_retrieve as hybrid_retrieve_impl

logger = structlog.get_logger(__name__)


def _split_sub_queries(query: str) -> list[str]:
    """Split a comparison query into distinct sub-queries.

    Heuristic: look for 'vs', 'versus', 'compare ... and ...', 'and' patterns.
    """
    lower = query.lower()
    parts: list[str] = []

    # Try splitting on ' vs ' or ' versus '
    for sep in (" vs ", " versus ", " vs. ", " compared to ", " compared with ", " and "):
        if sep in lower:
            raw_parts = query.split(sep)
            for p in raw_parts:
                p = p.strip()
                if p:
                    # Remove leading compare/compare ... between
                    p = _strip_compare_prefix(p)
                    parts.append(p)
            if len(parts) >= 2:
                return parts

    # Fallback: return the original query as a single sub-query
    return [_strip_compare_prefix(query)]


def _strip_compare_prefix(text: str) -> str:
    """Remove leading compare keywords to leave a clean sub-query."""
    lower = text.lower()
    for prefix in (
        "compare ",
        "comparing ",
        "difference between ",
        "differences between ",
        "what is the difference between ",
        "how does ",
        "how do ",
    ):
        if lower.startswith(prefix):
            return text[len(prefix):].strip()
    return text.strip()


async def retrieval_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    """Run parallel hybrid retrievals for sub-queries and record step."""
    query = str(state.get("query", ""))
    query_log_id = state.get("query_log_id")
    default_filters = state.get("default_filters", {})
    sub_queries = state.get("sub_queries", [])

    if not sub_queries:
        sub_queries = _split_sub_queries(query)

    step_input = {
        "query": query,
        "sub_queries": sub_queries,
        "default_filters": default_filters,
    }

    all_results: list[dict[str, Any]] = []
    errors: list[str] = []

    async def _retrieve_one(sub_q: str) -> list[dict[str, Any]]:
        try:
            result = await hybrid_retrieve_impl(
                sub_q,
                top_k=5,
                filters=default_filters,
                rerank=True,
            )
            raw_results = result.get("results", [])
            if isinstance(raw_results, list):
                return raw_results
            return []
        except Exception as exc:
            logger.warning("retrieval_sub_query_failed", sub_query=sub_q, error=str(exc))
            errors.append(str(exc))
            return []

    # Parallel retrieval
    results_per_query = await asyncio.gather(*[_retrieve_one(sq) for sq in sub_queries])

    seen_ids: set[str] = set()
    for rlist in results_per_query:
        for item in rlist:
            cid = str(item.get("chunk_id", ""))
            if cid and cid not in seen_ids:
                seen_ids.add(cid)
                all_results.append(item)

    step_output = {
        "results": all_results,
        "errors": errors,
        "sub_query_count": len(sub_queries),
    }

    if query_log_id:
        try:
            await record_step(
                query_log_id=query_log_id,
                agent_name="retrieval_agent",
                step=0,
                input_data=step_input,
                output_data=step_output,
            )
        except Exception as exc:
            logger.error("record_step_failed", agent="retrieval_agent", error=str(exc))

    new_state = dict(state)
    new_state["retrieved_chunks"] = all_results
    new_state["sub_queries"] = sub_queries
    if errors:
        new_state["error"] = f"Retrieval errors: {'; '.join(errors)}"
    return new_state
