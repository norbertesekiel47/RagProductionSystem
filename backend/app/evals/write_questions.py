"""Write three questions for every current passage, for one row of the ablation. About $0.09.

The first version of this project did this for every chunk at ingestion. Measuring it is the point.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from app.core.db import database, rows
from app.evals.ablation import CACHE
from app.evals.run import PEOPLE
from app.llm.budget import NoLimit
from app.llm.model import ModelError, OpenAIModel

_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["questions"],
    "properties": {"questions": {"type": "array", "items": {"type": "string"}}},
}


async def main() -> None:
    await database.open()
    spent = NoLimit()
    model, gate = OpenAIModel(spent), asyncio.Semaphore(50)
    async with database.reading_as(PEOPLE["admin"]) as connection:
        chunks = await rows(connection, "SELECT id, heading, body FROM chunks WHERE effective_to IS NULL")

    async def write(chunk: dict[str, Any]) -> tuple[str, list[str]]:
        async with gate:
            try:
                reply = await model.respond(
                    model="gpt-6-luna",
                    instructions="Write three short questions an employee might type that this passage answers. "
                    "Use everyday words, not the passage's words.",
                    items=[{"role": "user", "content": f"{chunk['heading']}\n{chunk['body']}"}],
                    schema=_SCHEMA,
                    effort="none",
                    max_output_tokens=400,
                )
                return chunk["id"], [str(text) for text in reply.parsed()["questions"][:3]]
            except ModelError:
                return chunk["id"], []

    written = dict(await asyncio.gather(*(write(chunk) for chunk in chunks)))
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "generated_questions.json").write_text(json.dumps(written))
    await database.close()
    print(f"{sum(map(len, written.values())):,} questions for {len(written):,} passages, ${spent.spent:.3f}")


if __name__ == "__main__":
    asyncio.run(main())
