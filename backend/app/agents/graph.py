from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from langgraph.graph import END, StateGraph

from app.agents.calculation_agent import calculation_agent_node
from app.agents.domain_expert_agent import domain_expert_agent_node
from app.agents.process_db import record_step
from app.agents.retrieval_agent import retrieval_agent_node
from app.agents.summarization_agent import summarization_agent_node
from app.agents.synthesis_agent import synthesis_agent_node

logger = structlog.get_logger(__name__)

AgentNode = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


_AGENT_TIMEOUT = 15.0
_OVERALL_TIMEOUT = 20.0


def _with_timeout(
    agent_func: AgentNode,
    agent_name: str,
    step: int,
    timeout: float = _AGENT_TIMEOUT,
) -> AgentNode:
    """Wrap an agent node with a per-step timeout.

    On timeout, record an error in process_states and return the current
    state so the graph can continue with partial results.
    """
    async def wrapper(state: dict[str, Any]) -> dict[str, Any]:
        query_log_id = state.get("query_log_id")
        try:
            return await asyncio.wait_for(agent_func(state), timeout=timeout)
        except TimeoutError:
            logger.warning(
                f"{agent_name}_timeout",
                query_log_id=query_log_id,
                timeout=timeout,
            )
            if query_log_id:
                try:
                    await record_step(
                        query_log_id=uuid.UUID(query_log_id),
                        agent_name=agent_name,
                        step=step,
                        input_data={"query": state.get("query"), "timeout": timeout},
                        output_data={
                            "error": f"{agent_name} timed out after {timeout}s",
                            "status": "timeout",
                        },
                    )
                except Exception as rec_exc:
                    logger.error("record_step_failed", agent=agent_name, error=str(rec_exc))
            new_state = dict(state)
            new_state["error"] = f"{agent_name} timed out after {timeout}s"
            return new_state
    return wrapper


def _build_agent_graph() -> Any:
    """Build the LangGraph topology for multi-agent execution.

    Sequential flow ensures all agents record steps while staying within
    the latency budget (retrieval + one synthesis LLM call are the
    dominant costs; intermediate agents are lightweight).

    Flow:
        START -> retrieval_agent -> summarization_agent -> calculation_agent
        -> domain_expert_agent -> synthesis_agent -> END
    """
    graph = StateGraph(dict[str, Any])  # type: ignore[type-var]

    graph.add_node("retrieval_agent", _with_timeout(retrieval_agent_node, "retrieval_agent", 0))  # type: ignore[call-overload]
    graph.add_node("summarization_agent", _with_timeout(summarization_agent_node, "summarization_agent", 1))  # type: ignore[call-overload]
    graph.add_node("calculation_agent", _with_timeout(calculation_agent_node, "calculation_agent", 2))  # type: ignore[call-overload]
    graph.add_node("domain_expert_agent", _with_timeout(domain_expert_agent_node, "domain_expert_agent", 3))  # type: ignore[call-overload]
    graph.add_node("synthesis_agent", _with_timeout(synthesis_agent_node, "synthesis_agent", 4))  # type: ignore[call-overload]

    graph.set_entry_point("retrieval_agent")
    graph.add_edge("retrieval_agent", "summarization_agent")
    graph.add_edge("summarization_agent", "calculation_agent")
    graph.add_edge("calculation_agent", "domain_expert_agent")
    graph.add_edge("domain_expert_agent", "synthesis_agent")
    graph.add_edge("synthesis_agent", END)

    return graph.compile()


_AGENT_GRAPH = _build_agent_graph()


async def run_multi_agent(
    query: str,
    query_log_id: str,
    plan: dict[str, Any],
    default_filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute the multi-agent graph for a query.

    Returns a dict with status, final_answer, citations, error, etc.
    """
    initial_state: dict[str, Any] = {
        "query": query,
        "query_log_id": query_log_id,
        "plan": plan,
        "default_filters": default_filters or {},
        "sub_queries": [],
        "retrieved_chunks": [],
        "summaries": [],
        "calculations": [],
        "domain_insights": [],
        "final_answer": None,
        "citations": [],
        "status": "in_progress",
        "error": None,
    }

    try:
        final_state = await asyncio.wait_for(
            _AGENT_GRAPH.ainvoke(initial_state),
            timeout=_OVERALL_TIMEOUT,
        )
    except TimeoutError:
        logger.error(
            "multi_agent_graph_overall_timeout",
            query_log_id=query_log_id,
            timeout=_OVERALL_TIMEOUT,
        )
        try:
            await record_step(
                query_log_id=uuid.UUID(query_log_id),
                agent_name="multi_agent_graph",
                step=99,
                input_data={"query": query, "timeout": _OVERALL_TIMEOUT},
                output_data={
                    "error": f"Multi-agent graph timed out after {_OVERALL_TIMEOUT}s",
                    "status": "timeout",
                },
            )
        except Exception as rec_exc:
            logger.error("record_step_failed", agent="multi_agent_graph", error=str(rec_exc))

        return {
            "status": "refused",
            "final_answer": None,
            "citations": [],
            "error": f"Multi-agent graph timed out after {_OVERALL_TIMEOUT}s",
        }
    except Exception as exc:
        logger.error("multi_agent_graph_failed", error=str(exc), query_log_id=query_log_id)
        # Record the failure
        try:
            await record_step(
                query_log_id=uuid.UUID(query_log_id),
                agent_name="multi_agent_graph",
                step=99,
                input_data={"query": query},
                output_data={"error": str(exc), "status": "failed"},
            )
        except Exception as rec_exc:
            logger.error("record_step_failed", agent="multi_agent_graph", error=str(rec_exc))

        return {
            "status": "refused",
            "final_answer": None,
            "citations": [],
            "error": str(exc),
        }

    final_answer = final_state.get("final_answer", "")
    chunks = final_state.get("retrieved_chunks", [])
    error = final_state.get("error")

    # Determine status
    canonical_refusal = "I cannot answer this from the available documents."
    status = "answered"
    if canonical_refusal.lower() in (final_answer or "").lower():
        status = "refused"

    # If there was an error but we still have an answer, keep answered with a note
    if error and status == "answered" and final_answer:
        status = "answered"

    return {
        "status": status,
        "final_answer": final_answer,
        "citations": chunks,
        "error": error,
    }
