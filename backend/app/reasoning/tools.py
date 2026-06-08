from __future__ import annotations

import re
from typing import Any

import numexpr  # type: ignore[import-untyped]
import structlog
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db import async_session
from app.ingestion.embed import embed_texts
from app.retrieval.bm25_search import bm25_search
from app.retrieval.hybrid import hybrid_retrieve as hybrid_retrieve_impl
from app.retrieval.vector_search import vector_search

logger = structlog.get_logger(__name__)

# SQL allowlist: only SELECT against documents or chunks tables
_SQL_READONLY_PATTERN = re.compile(
    r"^\s*SELECT\s+.*\s+FROM\s+(?:public\.)?(?:documents|chunks)\b",
    re.IGNORECASE | re.DOTALL,
)


async def vector_retrieve(args: dict[str, Any]) -> dict[str, Any]:
    """Vector retrieval tool."""
    query = str(args.get("query", ""))
    top_k = int(args.get("top_k", 10))
    filters = args.get("filters", {})
    usage_sink = args.get("_usage_sink")

    embeddings = await embed_texts([query], usage_sink=usage_sink)
    results = await vector_search(
        embeddings[0],
        top_k,
        access_levels=filters.get("access_levels"),
        departments=filters.get("departments"),
        updated_after=filters.get("updated_after"),
        include_superseded=filters.get("include_superseded", False),
    )
    return {
        "tool": "vector_retrieve",
        "results": [
            {"chunk_id": str(cid), "score": round(score, 6)}
            for cid, score in results
        ],
    }


async def bm25_retrieve(args: dict[str, Any]) -> dict[str, Any]:
    """BM25 keyword retrieval tool."""
    query = str(args.get("query", ""))
    top_k = int(args.get("top_k", 10))
    filters = args.get("filters", {})

    results = await bm25_search(
        query,
        top_k,
        access_levels=filters.get("access_levels"),
        departments=filters.get("departments"),
        updated_after=filters.get("updated_after"),
        include_superseded=filters.get("include_superseded", False),
    )
    return {
        "tool": "bm25_retrieve",
        "results": [
            {"chunk_id": str(cid), "score": round(score, 6)}
            for cid, score in results
        ],
    }


async def hybrid_retrieve(args: dict[str, Any]) -> dict[str, Any]:
    """Hybrid retrieval tool (vector + BM25 + RRF + optional rerank)."""
    query = str(args.get("query", ""))
    top_k = int(args.get("top_k", 10))
    filters = args.get("filters", {})
    rerank = bool(args.get("rerank", True))
    usage_sink = args.get("_usage_sink")

    result = await hybrid_retrieve_impl(
        query,
        top_k=top_k,
        filters=filters,
        rerank=rerank,
        usage_sink=usage_sink,
    )
    return {
        "tool": "hybrid_retrieve",
        "results": result.get("results", []),
        "took_ms": result.get("took_ms", 0),
    }


async def calculator(args: dict[str, Any]) -> dict[str, Any]:
    """Sandboxed calculator using numexpr.

    Non-numeric input is gracefully rejected without fabricating output.
    """
    expression = str(args.get("expression", "")).strip()
    if not expression:
        return {
            "tool": "calculator",
            "status": "refused",
            "reason": "No expression provided.",
        }

    # Block anything that looks like a non-mathematical string
    # Allow only numbers, operators, parentheses, spaces, decimals, scientific notation
    # and common math functions
    allowed_chars = set("0123456789+-*/().^% ")
    extra_tokens = {"e", "pi", "sin", "cos", "tan", "log", "ln", "sqrt", "abs", "exp"}

    # Quick heuristic: if expression contains letters not in allowed math tokens,
    # it's likely non-numeric input
    tokenized = re.findall(r"[a-zA-Z]+", expression)
    for token in tokenized:
        if token.lower() not in extra_tokens:
            return {
                "tool": "calculator",
                "status": "refused",
                "reason": f"Expression contains non-numeric token: '{token}'.",
            }

    # Additional guard: check each character is allowed or part of a token
    cleaned = re.sub(r"[a-zA-Z]+", "", expression)
    for ch in cleaned:
        if ch not in allowed_chars:
            return {
                "tool": "calculator",
                "status": "refused",
                "reason": f"Expression contains invalid character: '{ch}'.",
            }

    try:
        result = numexpr.evaluate(expression)
        # Convert numpy scalar to Python float/int
        if hasattr(result, "item"):
            result = result.item()
        return {
            "tool": "calculator",
            "status": "ok",
            "result": result,
        }
    except Exception as exc:
        logger.warning("calculator_error", expression=expression, error=str(exc))
        return {
            "tool": "calculator",
            "status": "refused",
            "reason": f"Could not evaluate expression: {exc}",
        }


async def sql_readonly(args: dict[str, Any]) -> dict[str, Any]:
    """Read-only SQL tool against documents/chunks tables.

    Only SELECT statements are allowed; statement must reference documents or chunks.
    """
    sql = str(args.get("sql", "")).strip()
    if not sql:
        return {
            "tool": "sql_readonly",
            "status": "refused",
            "reason": "No SQL statement provided.",
        }

    # Block any non-SELECT DML/DDL
    if not sql.upper().startswith("SELECT"):
        return {
            "tool": "sql_readonly",
            "status": "refused",
            "reason": "Only SELECT statements are allowed.",
        }

    if not _SQL_READONLY_PATTERN.match(sql):
        return {
            "tool": "sql_readonly",
            "status": "refused",
            "reason": "Query must SELECT FROM documents or chunks tables.",
        }

    try:
        async with async_session() as session:
            result = await session.execute(text(sql))
            rows = result.mappings().all()
            return {
                "tool": "sql_readonly",
                "status": "ok",
                "rows": [dict(row) for row in rows],
            }
    except SQLAlchemyError as exc:
        logger.warning("sql_readonly_error", sql=sql, error=str(exc))
        return {
            "tool": "sql_readonly",
            "status": "refused",
            "reason": f"Database error: {exc}",
        }


async def synthesize(args: dict[str, Any]) -> dict[str, Any]:
    """Synthesize tool: collects outputs from prior steps.

    The actual answer generation is handled by the /query route after all
    steps complete.  This tool exists so the executor does not crash on
    planner-generated synthesize steps, and it surfaces dependency outputs
    for downstream consumption.
    """
    dep_outputs = args.get("_dependency_outputs", [])
    collected_results: list[dict[str, Any]] = []
    for dep in dep_outputs:
        if isinstance(dep, dict) and "results" in dep:
            for item in dep["results"]:
                if isinstance(item, dict) and "chunk_id" in item:
                    collected_results.append(item)
    return {
        "tool": "synthesize",
        "status": "ok",
        "results": collected_results,
    }


TOOL_REGISTRY: dict[str, Any] = {
    "vector_retrieve": vector_retrieve,
    "bm25_retrieve": bm25_retrieve,
    "hybrid_retrieve": hybrid_retrieve,
    "calc": calculator,
    "sql": sql_readonly,
    "retrieve": hybrid_retrieve,  # alias for planner convenience
    "synthesize": synthesize,
}
