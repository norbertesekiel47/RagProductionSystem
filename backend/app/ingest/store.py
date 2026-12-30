"""Turn one page into rows. Slow work (parsing, embedding) happens before the transaction opens."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.core.db import Connection, one, rows
from app.core.users import ADMIN_ONLY, EVERYONE, GROUPS
from app.ingest.chunk import Passage, split_page
from app.llm.vectors import Embedder, Vector, literal

MAX_CHARS = 200_000
Progress = Callable[[str], Awaitable[None]]


class DocumentError(ValueError):
    """The document cannot be ingested, and trying again will not help."""


@dataclass(frozen=True)
class NewDocument:
    source: str
    title: str
    groups: tuple[str, ...]
    effective_from: date
    body: str
    url: str = ""

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_/-]{1,150}", self.source):
            raise DocumentError("the source name may use lower-case letters, digits, / _ and -")
        if not self.title.strip() or len(self.title) > 200:
            raise DocumentError("the title must have 1 to 200 characters")
        if not self.groups or not set(self.groups) <= set(GROUPS):
            raise DocumentError(f"groups must be one or more of: {', '.join(GROUPS)}")
        if not self.body.strip() or len(self.body) > MAX_CHARS:
            raise DocumentError(f"the document must have 1 to {MAX_CHARS:,} characters")

    @property
    def id(self) -> str:
        return f"{self.source}@{self.effective_from.isoformat()}"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body.encode()).hexdigest()

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> NewDocument:
        return cls(
            source=payload["source"],
            title=payload["title"],
            groups=tuple(payload["groups"]),
            effective_from=date.fromisoformat(payload["effective_from"]),
            body=payload["body"],
            url=payload.get("url", ""),
        )

    def payload(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "title": self.title,
            "groups": list(self.groups),
            "effective_from": self.effective_from.isoformat(),
            "body": self.body,
            "url": self.url,
        }


@dataclass(frozen=True)
class Prepared:
    document: NewDocument
    passages: list[Passage]
    vectors: list[Vector]


def chunk_id(document: NewDocument, ordinal: int, passage: Passage, length: int = 8) -> str:
    """The same page always gives the same ids, on any machine."""
    return hashlib.sha256(f"{document.id}#{ordinal}#{passage.body}".encode()).hexdigest()[:length]


async def _free_ids(connection: Connection, document: NewDocument, passages: Sequence[Passage]) -> list[str]:
    """Short ids cost the model few tokens, but two of 50,000 passages may well share one. The later one is longer."""
    ids = [chunk_id(document, n, passage) for n, passage in enumerate(passages)]
    found = await rows(connection, "SELECT id FROM chunks WHERE id = ANY(%s)", (ids,))
    taken = {row["id"] for row in found}
    for n, passage in enumerate(passages):
        if ids[n] in taken:
            ids[n] = chunk_id(document, n, passage, length=32)
        taken.add(ids[n])
    return ids


def narrowed(older: Sequence[str], newer: Sequence[str]) -> list[str]:
    """Who may open an older version: only people who may open the one after it too."""
    if EVERYONE in newer:
        return list(older)
    if EVERYONE in older:
        return list(newer)
    return [group for group in older if group in newer] or [ADMIN_ONLY]


async def narrow_history(connection: Connection, today: date, source: str | None = None) -> int:
    """Closing a page to a group closes its older versions too, on the day the new one starts.

    It only ever takes access away. Opening a page to more people does not open what it used to say.
    """
    found = await rows(
        connection,
        """SELECT id, source, groups FROM documents
            WHERE effective_from <= %(today)s AND (%(source)s::text IS NULL OR source = %(source)s)
            ORDER BY source, effective_from DESC""",
        {"today": today, "source": source},
    )
    changed = 0
    after: dict[str, list[str]] = {}
    for row in found:
        groups = narrowed(row["groups"], after.get(row["source"], [EVERYONE]))
        after[row["source"]] = groups
        if groups != row["groups"]:
            await connection.execute("UPDATE documents SET groups = %s WHERE id = %s", (groups, row["id"]))
            changed += 1
    return changed


async def remove(connection: Connection, document_id: str) -> dict[str, Any]:
    """Delete one version of a page. The version before it lasts again until the next one starts."""
    source = document_id.partition("@")[0]
    await _lock(connection, source)
    gone = await one(
        connection, "DELETE FROM documents WHERE id = %s RETURNING effective_from, effective_to", (document_id,)
    )
    if gone:
        await connection.execute(
            "UPDATE documents SET effective_to = %s WHERE source = %s AND effective_to = %s",
            (gone["effective_to"], source, gone["effective_from"]),
        )
    return {"document_id": document_id, "passages": 0, "changed": gone is not None}


async def _lock(connection: Connection, source: str) -> None:
    """One change to a page at a time, until the transaction ends."""
    await connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (source,))


def embedding_text(passage: Passage) -> str:
    return f"{passage.heading}\n{passage.body}"


async def _ignore(stage: str) -> None:
    return None


async def prepare(document: NewDocument, embedder: Embedder, progress: Progress = _ignore) -> Prepared:
    await progress("splitting")
    passages = split_page(document.title, document.body)
    if not passages:
        raise DocumentError("the document has headings but no text")
    await progress(f"embedding {len(passages)} passages")
    vectors = await embedder.embed([embedding_text(passage) for passage in passages])
    return Prepared(document, passages, vectors)


async def save(connection: Connection, prepared: Prepared) -> dict[str, Any]:
    """Write one version of a page inside the caller's transaction, and close the version before it."""
    document = prepared.document
    await _lock(connection, document.source)
    same = await one(connection, "SELECT title, sha256, groups FROM documents WHERE id = %s", (document.id,))
    unchanged = same and (same["title"], same["sha256"]) == (document.title, document.sha256)
    if same and unchanged and set(same["groups"]) == set(document.groups):
        return {"document_id": document.id, "passages": len(prepared.passages), "changed": False}
    if same:
        await connection.execute("DELETE FROM documents WHERE id = %s", (document.id,))

    later = await one(
        connection,
        "SELECT min(effective_from) AS starts FROM documents WHERE source = %s AND effective_from > %s",
        (document.source, document.effective_from),
    )
    await connection.execute(
        """UPDATE documents SET effective_to = %(starts)s
            WHERE source = %(source)s AND effective_from < %(starts)s
              AND (effective_to IS NULL OR effective_to > %(starts)s)""",
        {"source": document.source, "starts": document.effective_from},
    )
    await connection.execute(
        """INSERT INTO documents (id, source, title, url, groups, effective_from, effective_to, sha256, body)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            document.id,
            document.source,
            document.title,
            document.url,
            list(document.groups),
            document.effective_from,
            later["starts"] if later else None,
            document.sha256,
            document.body,
        ),
    )
    await _save_passages(connection, document, prepared.passages, prepared.vectors)
    await narrow_history(connection, date.today(), document.source)
    return {"document_id": document.id, "passages": len(prepared.passages), "changed": True}


async def _save_passages(
    connection: Connection, document: NewDocument, passages: Sequence[Passage], vectors: Sequence[Vector]
) -> None:
    ids = await _free_ids(connection, document, passages)
    async with connection.cursor() as cursor:
        # groups and effective_from are placeholders here: a trigger sets both from the document.
        await cursor.executemany(
            """INSERT INTO chunks (id, document_id, ordinal, kind, heading, body, start_char, end_char, n_terms,
                                   embedding, groups, effective_from)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, %s::halfvec, '{}', current_date)""",
            [
                (
                    ids[n],
                    document.id,
                    n,
                    passage.kind,
                    passage.heading,
                    passage.body,
                    passage.start,
                    passage.end,
                    literal(vector),
                )
                for n, (passage, vector) in enumerate(zip(passages, vectors, strict=True))
            ],
        )
    await connection.execute(
        """INSERT INTO chunk_terms (lexeme, chunk_id, tf, groups)
           SELECT word.lexeme, c.id, least(cardinality(word.positions), 255), '{}'
             FROM chunks c, unnest(to_tsvector('english', c.heading || ' ' || c.body)) AS word
            WHERE c.document_id = %s""",
        (document.id,),
    )
    await connection.execute(
        """UPDATE chunks c SET n_terms = t.total
             FROM (SELECT chunk_id, sum(tf) AS total FROM chunk_terms GROUP BY chunk_id) t
            WHERE t.chunk_id = c.id AND c.document_id = %s""",
        (document.id,),
    )
