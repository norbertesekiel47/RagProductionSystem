from __future__ import annotations

import logging

import openai
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)


class SummaryOutput(BaseModel):
    summary: str


async def generate_summary(text: str) -> str:
    client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    model = settings.GENERATION_MODEL
    try:
        resp = await client.beta.chat.completions.parse(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a helpful summarizer. Summarize the provided text in exactly 2-4 clear sentences. "
                        "Never write fewer than 2 sentences or more than 4 sentences. "
                        "Return a JSON object with a single key 'summary' containing the summary string."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Summarize the following text:\n\n{text}",
                },
            ],
            response_format=SummaryOutput,
        )
        parsed = resp.choices[0].message.parsed
        if parsed is None or not isinstance(parsed.summary, str):
            return ""
        summary = parsed.summary.strip()
        return summary
    except Exception as exc:
        logger.warning("Summary generation failed: %s", exc)
        return ""
