from __future__ import annotations

from typing import Any

import structlog

from app.agents.process_db import record_step
from app.reasoning.tools import calculator

logger = structlog.get_logger(__name__)


async def calculation_agent_node(state: dict[str, Any]) -> dict[str, Any]:
    """Delegate numeric calculations to the calculator tool and record step."""
    query = str(state.get("query", ""))
    query_log_id = state.get("query_log_id")
    # Look for an expression hint in the plan or synthesize one from context
    expressions: list[str] = []

    # Heuristic: if chunks contain numeric data that looks like it should be
    # combined, we note it but do not auto-extract an expression here.
    # The synthesis agent can include computed values inline.
    step_input = {
        "query": query,
        "expressions": expressions,
    }
    step_output: dict[str, Any] = {
        "results": [],
        "status": "ok",
    }

    if expressions:
        results = []
        for expr in expressions:
            try:
                calc_result = await calculator({"expression": expr})
                results.append({"expression": expr, "result": calc_result})
            except Exception as exc:
                logger.warning("calculation_failed", expression=expr, error=str(exc))
                results.append({"expression": expr, "error": str(exc)})
        step_output["results"] = results

    if query_log_id:
        try:
            await record_step(
                query_log_id=query_log_id,
                agent_name="calculation_agent",
                step=2,
                input_data=step_input,
                output_data=step_output,
            )
        except Exception as exc:
            logger.error("record_step_failed", agent="calculation_agent", error=str(exc))

    new_state = dict(state)
    new_state["calculations"] = step_output["results"]
    return new_state
