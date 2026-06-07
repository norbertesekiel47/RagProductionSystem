from __future__ import annotations

import logging

import openai
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)


class QuestionsOutput(BaseModel):
    questions: list[str]


def _dedupe_questions(questions: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for q in questions:
        normalized = q.strip().rstrip("?").strip().lower()
        if normalized and normalized not in seen:
            seen.add(normalized)
            out.append(q.strip())
    return out


async def generate_questions(text: str) -> list[str]:
    client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    model = settings.GENERATION_MODEL
    try:
        resp = await client.beta.chat.completions.parse(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a question generator. Generate 3-5 hypothetical questions "
                        "that someone might ask about the provided text. Each question must "
                        "end with a question mark. Return exactly 3-5 items, no more, no fewer. "
                        "Return a JSON object with a single key 'questions' containing a list "
                        "of strings."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Generate hypothetical questions for the following text:\n\n{text}",
                },
            ],
            response_format=QuestionsOutput,
        )
        parsed = resp.choices[0].message.parsed
        if parsed is None or not isinstance(parsed.questions, list):
            return []
        result = _dedupe_questions(parsed.questions)
        # Enforce 3-5 range
        return result[:5]
    except Exception as exc:
        logger.warning("Question generation failed: %s", exc)
        return []
