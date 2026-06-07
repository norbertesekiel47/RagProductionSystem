from __future__ import annotations

import logging

import openai
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)


class KeywordsOutput(BaseModel):
    keywords: list[str]


def _dedupe_lowercase(keywords: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for k in keywords:
        lower = k.strip().lower()
        if lower and lower not in seen:
            seen.add(lower)
            out.append(lower)
    return out


async def extract_keywords(text: str) -> list[str]:
    client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    model = settings.GENERATION_MODEL
    try:
        resp = await client.beta.chat.completions.parse(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a keyword extractor. Extract 5-10 key terms or entities "
                        "from the provided text. Return exactly 5-10 items, no more, no fewer. "
                        "Return a JSON object with a single key 'keywords' containing a list "
                        "of lowercase, deduplicated strings."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Extract keywords from the following text:\n\n{text}",
                },
            ],
            response_format=KeywordsOutput,
        )
        parsed = resp.choices[0].message.parsed
        if parsed is None or not isinstance(parsed.keywords, list):
            return []
        result = _dedupe_lowercase(parsed.keywords)
        # Enforce 5-10 range
        return result[:10]
    except Exception as exc:
        logger.warning("Keyword extraction failed: %s", exc)
        return []
