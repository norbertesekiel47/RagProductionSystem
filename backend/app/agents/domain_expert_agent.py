from __future__ import annotations

from typing import Any

import structlog

from app.agents.process_db import record_step

logger = structlog.get_logger(__name__)


def _infer_domain(query: str) -> str:
    """Infer the domain from query keywords for lightweight expert routing."""
    lower = query.lower()
    if any(k in lower for k in ("hr", "parental leave", "benefit", "discrimination", "pto")):
        return "HR"
    if any(k in lower for k in ("security", "incident", "vulnerability", "breach")):
        return "Security"
    if any(k in lower for k in ("refund", "pricing", "cost", "price", "dollar")):
        return "Finance"
    if any(k in lower for k in ("product", "spec", "feature", "aurora")):
        return "Product"
    return "General"


async def domain_expert_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    """Add domain-specific context and record step."""
    query = str(state.get("query", ""))
    query_log_id = state.get("query_log_id")
    chunks = state.get("retrieved_chunks", [])

    domain = _infer_domain(query)
    doc_departments = {c.get("department") for c in chunks if c.get("department")}

    insight = f"Domain: {domain}."
    if doc_departments:
        insight += f" Documents span departments: {', '.join(sorted(doc_departments))}."

    step_input = {
        "query": query,
        "domain": domain,
    }
    step_output = {
        "insight": insight,
        "domain": domain,
    }

    if query_log_id:
        try:
            await record_step(
                query_log_id=query_log_id,
                agent_name="domain_expert_agent",
                step=3,
                input_data=step_input,
                output_data=step_output,
            )
        except Exception as exc:
            logger.error("record_step_failed", agent="domain_expert_agent", error=str(exc))

    new_state = dict(state)
    new_state["domain_insights"] = [insight]
    return new_state
