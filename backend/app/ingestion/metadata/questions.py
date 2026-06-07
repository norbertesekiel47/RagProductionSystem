from __future__ import annotations

import logging

from pydantic import BaseModel

from app.config import settings
from app.llm.openai_client import openai_client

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


async def generate_questions(text: str, chunk_type: str = "paragraph") -> list[str]:
    model = settings.GENERATION_MODEL
    if chunk_type == "table":
        system_content = (
            "You are a question generator. The provided text is a data table. "
            "Generate 3-5 hypothetical questions that someone might ask about specific "
            "values, comparisons, or facts contained in the table rows. Focus on concrete "
            "data points (e.g., 'How many weeks of parental leave do California employees get?', "
            "'Which state has the longest parental leave?'). Each question must end with a "
            "question mark. Return exactly 3-5 items, no more, no fewer. "
            "Return a JSON object with a single key 'questions' containing a list "
            "of strings."
        )
    else:
        system_content = (
            "You are a question generator. Generate 3-5 hypothetical questions "
            "that someone might ask about the provided text. Each question must "
            "end with a question mark. Return exactly 3-5 items, no more, no fewer. "
            "Return a JSON object with a single key 'questions' containing a list "
            "of strings."
        )
    try:
        resp = await openai_client.chat_completion(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": system_content,
                },
                {
                    "role": "user",
                    "content": f"Generate hypothetical questions for the following text:\n\n{text}",
                },
            ],
            response_format=QuestionsOutput,
        )
        parsed = resp.choices[0].message.parsed  # type: ignore[attr-defined]
        if parsed is None or not isinstance(parsed.questions, list):
            return []
        result = _dedupe_questions(parsed.questions)
        # Enforce 3-5 range
        return result[:5]
    except Exception as exc:
        logger.warning("Question generation failed: %s", exc)
        return []
