"""How often one caller may ask. Counts live in Postgres, so every copy of the API shares them."""

from __future__ import annotations

from app.core.db import Database, one


async def allow(database: Database, caller: str, limit: int, seconds: int) -> bool:
    """Count this request in the current window, and say whether it is within the limit."""
    async with database.anonymous() as connection:
        row = await one(
            connection,
            """INSERT INTO request_counts (caller, window_start, n)
               VALUES (%(caller)s, to_timestamp(floor(extract(epoch FROM now()) / %(s)s) * %(s)s), 1)
               ON CONFLICT (caller, window_start) DO UPDATE SET n = request_counts.n + 1 RETURNING n""",
            {"caller": f"{caller}/{seconds}", "s": seconds},
        )
        await connection.execute("DELETE FROM request_counts WHERE window_start < now() - interval '2 days'")
    return row is not None and row["n"] <= limit
