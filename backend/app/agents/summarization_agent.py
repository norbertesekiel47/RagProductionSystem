from __future__ import annotations

from typing import Any

import structlog

from app.agents.process_db import record_step

logger = structlog.get_logger(__name__)


def _condense_chunks(chunks: list[dict[str, Any]], max_chars: int = 2000) -> str:
    """Produce a concise condensation of retrieved chunks.

    For M6 we avoid an extra LLM call for summarization to stay within
    latency budget; we concatenate chunk texts with source labels and
    truncate to max_chars.
    """
    parts: list[str] = []
    total = 0
    for i, chunk in enumerate(chunks, start=1):
        heading = chunk.get("section_heading", "")
        text = chunk.get("text", "")
        label = f"[{i}] {heading}\n{text}"
        if total + len(label) > max_chars:
            remaining = max_chars - total
            if remaining > 20:
                parts.append(label[:remaining])
            parts.append("\n... [truncated]")
            break
        parts.append(label)
        total += len(label) + 2
    return "\n\n".join(parts)


async def summarization_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    """Condense retrieved chunks and record step."""
    query = str(state.get("query", ""))
    query_log_id = state.get("query_log_id")
    chunks = state.get("retrieved_chunks", [])

    summary = _condense_chunks(chunks)

    step_input = {
        "query": query,
        "chunk_count": len(chunks),
    }
    step_output = {
        "summary": summary,
        "summary_length": len(summary),
    }

    if query_log_id:
        try:
            await record_step(
                query_log_id=query_log_id,
                agent_name="summarization_agent",
                step=1,
                input_data=step_input,
                output_data=step_output,
            )
        except Exception as exc:
            logger.error("record_step_failed", agent="summarization_agent", error=str(exc))

    new_state = dict(state)
    new_state["summaries"] = [summary]
    return new_state
