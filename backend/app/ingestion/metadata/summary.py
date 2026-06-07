from __future__ import annotations

import logging
import re

import openai
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)


class SummaryOutput(BaseModel):
    summary: str


def _count_sentences(text: str) -> int:
    """Count sentences by splitting on terminal punctuation."""
    return len([s for s in re.split(r"[.!?]+", text) if s.strip()])


def _count_words(text: str) -> int:
    return len(text.split())


async def _generate_summary_once(text: str, *, strict: bool = False) -> str:
    client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    model = settings.GENERATION_MODEL
    system_msg = (
        "You are a helpful summarizer. Summarize the provided text in exactly 2-4 clear sentences. "
        "Never write fewer than 2 sentences or more than 4 sentences. "
    )
    if strict:
        system_msg += (
            "This is a STRICT retry. You MUST produce at least 2 sentences and at least 30 words. "
            "If the text is short, expand by including related context, implications, or examples. "
        )
    system_msg += "Return a JSON object with a single key 'summary' containing the summary string."
    try:
        resp = await client.beta.chat.completions.parse(
            model=model,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": f"Summarize the following text:\n\n{text}"},
            ],
            response_format=SummaryOutput,
        )
        parsed = resp.choices[0].message.parsed
        if parsed is None or not isinstance(parsed.summary, str):
            return ""
        return parsed.summary.strip()
    except Exception as exc:
        logger.warning("Summary generation failed: %s", exc)
        return ""


async def generate_summary(text: str) -> str:
    summary = await _generate_summary_once(text, strict=False)
    if _count_sentences(summary) < 2 or _count_words(summary) < 30:
        logger.info(
            "Summary too short (%d sentences, %d words); retrying strictly.",
            _count_sentences(summary),
            _count_words(summary),
        )
        summary = await _generate_summary_once(text, strict=True)
    return summary
