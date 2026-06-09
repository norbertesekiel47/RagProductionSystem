"""LLM judges for faithfulness and relevance evaluation."""

from __future__ import annotations

from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field

from app.config import settings
from app.llm.openai_client import openai_client

logger = structlog.get_logger(__name__)


class JudgeOutput(BaseModel):
    """Structured output from an LLM judge."""

    score: float = Field(ge=0.0, le=1.0)
    verdict: Literal["pass", "warn", "fail"]
    rationale: str


async def _run_judge(
    judge_name: str,
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    try:
        resp = await openai_client.chat_completion(
            messages=messages,
            model=settings.GENERATION_MODEL,
            response_format=JudgeOutput,
        )
        parsed = getattr(resp.choices[0].message, "parsed", None)
        if parsed is None:
            raise ValueError(f"{judge_name} returned empty parsed content")
        result = JudgeOutput.model_validate(parsed)
        return {
            "judge_name": judge_name,
            "score": result.score,
            "verdict": result.verdict,
            "rationale": result.rationale,
        }
    except Exception as exc:
        logger.error(f"{judge_name}_judge_failed", error=str(exc))
        return {
            "judge_name": judge_name,
            "score": 0.0,
            "verdict": "fail",
            "rationale": f"{judge_name} judge error: {exc}",
        }


async def faithfulness_judge(
    query: str,
    answer: str,
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Judge whether the answer is faithful to the retrieved chunks."""
    chunk_texts = "\n\n".join(
        f"[{i+1}] {c.get('section_heading', '')}\n{c.get('text', '')}"
        for i, c in enumerate(chunks)
    )
    system_prompt = (
        "You are a Faithfulness Judge. Evaluate whether an answer is fully supported by "
        "the provided document chunks.\n\n"
        "Rules:\n"
        "- Score 1.0 if every claim in the answer is directly supported by the chunks.\n"
        "- Score 0.0 if the answer contains hallucinations or unsupported claims.\n"
        "- verdict=pass for score >= 0.9, verdict=warn for 0.5-0.9, verdict=fail for < 0.5.\n"
    )
    user_prompt = (
        f"Question: {query}\n\n"
        f"Answer: {answer}\n\n"
        f"Document chunks:\n{chunk_texts}\n\n"
        "Evaluate the faithfulness of the answer."
    )
    return await _run_judge("faithfulness", system_prompt, user_prompt)


async def relevance_judge(
    query: str,
    answer: str,
) -> dict[str, Any]:
    """Judge whether the answer directly addresses the query."""
    system_prompt = (
        "You are a Relevance Judge. Evaluate whether an answer directly addresses the user's question.\n\n"
        "Rules:\n"
        "- Score 1.0 if the answer is directly on-topic and complete.\n"
        "- Score 0.0 if the answer is completely off-topic or evasive.\n"
        "- verdict=pass for score >= 0.9, verdict=warn for 0.5-0.9, verdict=fail for < 0.5.\n"
    )
    user_prompt = (
        f"Question: {query}\n\n"
        f"Answer: {answer}\n\n"
        "Evaluate the relevance of the answer."
    )
    return await _run_judge("relevance", system_prompt, user_prompt)


async def completeness_judge(
    query: str,
    answer: str,
) -> dict[str, Any]:
    """Judge whether the answer is complete relative to the question asked."""
    system_prompt = (
        "You are a Completeness Judge. Evaluate whether an answer fully covers all aspects "
        "of the user's question.\n\n"
        "Rules:\n"
        "- Score 1.0 if the answer addresses every part of the question with no missing information.\n"
        "- Score 0.0 if the answer misses major parts of the question or is evasive.\n"
        "- verdict=pass for score >= 0.9, verdict=warn for 0.5-0.9, verdict=fail for < 0.5.\n"
    )
    user_prompt = (
        f"Question: {query}\n\n"
        f"Answer: {answer}\n\n"
        "Evaluate the completeness of the answer."
    )
    return await _run_judge("completeness", system_prompt, user_prompt)


async def conciseness_judge(
    query: str,
    answer: str,
) -> dict[str, Any]:
    """Judge whether the answer is appropriately concise."""
    system_prompt = (
        "You are a Conciseness Judge. Evaluate whether an answer is appropriately concise "
        "without unnecessary verbosity or repetition.\n\n"
        "Rules:\n"
        "- Score 1.0 if the answer is crisp, focused, and free of redundant phrasing.\n"
        "- Score 0.0 if the answer is rambling, repetitive, or much longer than needed.\n"
        "- verdict=pass for score >= 0.9, verdict=warn for 0.5-0.9, verdict=fail for < 0.5.\n"
    )
    user_prompt = (
        f"Question: {query}\n\n"
        f"Answer: {answer}\n\n"
        "Evaluate the conciseness of the answer."
    )
    return await _run_judge("conciseness", system_prompt, user_prompt)


async def tone_judge(
    query: str,
    answer: str,
) -> dict[str, Any]:
    """Judge whether the answer has an appropriate professional tone."""
    system_prompt = (
        "You are a Tone Judge. Evaluate whether an answer maintains a professional, "
        "helpful, and respectful tone.\n\n"
        "Rules:\n"
        "- Score 1.0 if the tone is consistently professional, polite, and helpful.\n"
        "- Score 0.0 if the tone is rude, condescending, overly casual, or inappropriate.\n"
        "- verdict=pass for score >= 0.9, verdict=warn for 0.5-0.9, verdict=fail for < 0.5.\n"
    )
    user_prompt = (
        f"Question: {query}\n\n"
        f"Answer: {answer}\n\n"
        "Evaluate the tone of the answer."
    )
    return await _run_judge("tone", system_prompt, user_prompt)


async def run_judges(
    query: str,
    answer: str,
    chunks: list[dict[str, Any]] | None = None,
    judges: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Run a set of judges and return their results."""
    all_judges = ["faithfulness", "relevance", "completeness", "conciseness", "tone"]
    requested = judges or all_judges
    results: list[dict[str, Any]] = []

    for judge_name in requested:
        if judge_name == "faithfulness":
            result = await faithfulness_judge(query, answer, chunks or [])
        elif judge_name == "relevance":
            result = await relevance_judge(query, answer)
        elif judge_name == "completeness":
            result = await completeness_judge(query, answer)
        elif judge_name == "conciseness":
            result = await conciseness_judge(query, answer)
        elif judge_name == "tone":
            result = await tone_judge(query, answer)
        else:
            continue
        results.append(result)

    return results
