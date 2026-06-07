from __future__ import annotations

import time
from typing import Any

import structlog

from app.agents.process_db import record_step
from app.config import settings
from app.llm.openai_client import openai_client

logger = structlog.get_logger(__name__)


async def synthesis_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    """Compose the final answer with comparative connectives when comparing.

    Records the synthesis step in process_states.
    """
    query = str(state.get("query", ""))
    query_log_id = state.get("query_log_id")
    chunks = state.get("retrieved_chunks", [])
    summaries = state.get("summaries", [])
    calculations = state.get("calculations", [])
    domain_insights = state.get("domain_insights", [])
    existing_error = state.get("error")

    # Build context block
    context_parts: list[str] = []
    for i, chunk in enumerate(chunks, start=1):
        heading = chunk.get("section_heading", "")
        text = chunk.get("text", "")
        context_parts.append(f"[{i}] {heading}\n{text}")
    context_block = "\n\n".join(context_parts)

    if summaries:
        context_block += "\n\n--- Summaries ---\n" + "\n".join(summaries)

    if calculations:
        context_block += "\n\n--- Calculations ---\n" + str(calculations)

    if domain_insights:
        context_block += "\n\n--- Domain Insights ---\n" + "\n".join(domain_insights)

    is_comparison = any(
        kw in query.lower()
        for kw in ("compare", "versus", "vs", "difference between", "how does", "vs.")
    )

    system_prompt = (
        "You are a helpful assistant that answers questions based ONLY on the provided documents.\n\n"
        "Instructions:\n"
        "- Answer the question using ONLY the information in the context above.\n"
        "- If the context does not contain enough information to answer, say exactly:\n"
        "  'I cannot answer this from the available documents.'\n"
        "- Cite the source numbers [1], [2], etc. inline in your answer.\n"
    )

    if is_comparison:
        system_prompt += (
            "- This is a comparison query. Use comparative language such as:\n"
            "  'compared to', 'whereas', 'while', 'in contrast', 'differs', 'difference', 'both', 'however'.\n"
            "- Ensure the answer mentions both sides of the comparison explicitly.\n"
        )

    if existing_error:
        system_prompt += (
            f"\n- NOTE: Some retrieval steps encountered errors ({existing_error}). "
            "Provide the best partial answer you can, and note the limitation briefly.\n"
        )

    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": f"Question: {query}\n\nContext:\n{context_block}\n\nAnswer:",
        },
    ]

    start = time.time()
    try:
        resp = await openai_client.chat_completion(
            messages=messages,
            model=settings.GENERATION_MODEL,
        )
        latency_ms = int((time.time() - start) * 1000)
        answer = resp.choices[0].message.content or ""
        usage = getattr(resp, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", 0) if usage else 0
        completion_tokens = getattr(usage, "completion_tokens", 0) if usage else 0
        logger.info(
            "synthesis_llm_call",
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
    except Exception as exc:
        logger.error("synthesis_llm_failed", error=str(exc))
        answer = "I cannot answer this from the available documents."

    step_input = {
        "query": query,
        "chunk_count": len(chunks),
        "is_comparison": is_comparison,
    }
    step_output = {
        "final_answer": answer,
        "is_comparison": is_comparison,
    }

    if query_log_id:
        try:
            await record_step(
                query_log_id=query_log_id,
                agent_name="synthesis_agent",
                step=4,
                input_data=step_input,
                output_data=step_output,
            )
        except Exception as exc:
            logger.error("record_step_failed", agent="synthesis_agent", error=str(exc))

    new_state = dict(state)
    new_state["final_answer"] = answer
    return new_state
