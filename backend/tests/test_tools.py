"""What each tool returns, and which version of a page a search reads."""

from __future__ import annotations

from typing import Any

import pytest

from app.agent.tools import TOOLS, Toolbox, ToolResult
from app.retrieval.search import Weights, fuse, search
from tests.leaks import forbidden
from tests.pages import page
from tests.read_paths import some, targets
from tests.world import PEOPLE, World


async def use(world: World, name: str, **arguments: Any) -> ToolResult:
    return await Toolbox(PEOPLE["new_hire"], world.database, world.embedder).run(name, arguments)


def texts(result: ToolResult) -> str:
    return " ".join(passage["text"] for passage in result.for_model["passages"])


async def test_search_reads_todays_rules_unless_a_date_is_given(small: World) -> None:
    today = await use(small, "search", query="paid annual leave", as_of=None)
    then = await use(small, "search", query="paid annual leave", as_of="2024-12-31")
    before = await use(small, "search", query="paid annual leave", as_of="2023-12-31")
    assert "25 days" in texts(today)
    assert "20 days" not in texts(today)
    assert "20 days" in texts(then)
    assert "25 days" not in texts(then)
    assert before.for_model["passages"] == []


async def test_a_version_ends_on_the_day_the_next_one_starts(small: World) -> None:
    assert "20 days" in texts(await use(small, "search", query="annual leave", as_of="2025-05-31"))
    assert "25 days" in texts(await use(small, "search", query="annual leave", as_of="2025-06-01"))


async def test_a_page_dated_in_the_future_is_not_todays_rule(small: World) -> None:
    await small.add(page("leave", "Every team member gets 40 days of paid annual leave.", day="2099-01-01"))
    today = texts(await use(small, "search", query="paid annual leave", as_of=None))
    assert "25 days" in today
    assert "40 days" not in today
    assert "40 days" in texts(await use(small, "search", query="paid annual leave", as_of="2099-06-01"))


async def test_compare_versions_shows_each_version_with_its_dates(small: World) -> None:
    (current,) = small.sql("SELECT id FROM chunks WHERE document_id = 'leave@2025-06-01' AND ordinal = 0")
    result = await use(small, "compare_versions", passage_id=current[0], topic="annual leave")
    assert result.for_model["versions"] == ["2024-01-01 to 2025-06-01", "2025-06-01 to now"]
    assert "20 days" in texts(result)
    assert "25 days" in texts(result)


async def test_read_more_gives_the_neighbours_in_page_order(empty: World) -> None:
    body = "\n\n".join(f"## Part {n}\n\nThis is what part {n} says." for n in range(8))
    await empty.add(page("manual", body))
    (middle,) = empty.sql("SELECT id FROM chunks WHERE ordinal = 4")
    result = await use(empty, "read_more", passage_id=middle[0])
    assert [passage["text"][-7:-6] for passage in result.for_model["passages"]] == ["2", "3", "4", "5", "6"]


async def test_the_trace_of_a_tool_holds_ids_and_no_text(small: World) -> None:
    result = await use(small, "search", query="paid annual leave", as_of=None)
    assert result.for_trace["hits"][0].keys() == {"chunk_id", "score", "ranks"}


async def test_no_tool_takes_sql_or_a_person() -> None:
    taken = {name for tool in TOOLS for name in tool["parameters"]["properties"]}
    assert taken == {"query", "as_of", "passage_id", "topic", "expression", "found", "sentences"}


@pytest.mark.parametrize(
    "query", ["'; DROP TABLE documents; --", "%s %(query)s", "a & | ! ( ) :* <->", "\\", "   ", "🎉", "x" * 5_000]
)
async def test_a_query_is_never_read_as_code(small: World, query: str) -> None:
    result = await use(small, "search", query=query, as_of=None)
    assert "error" not in result.for_model
    assert small.sql("SELECT count(*) FROM documents") == [(6,)]


def test_fusion_by_hand() -> None:
    fused = fuse([(["a", "b"], 1.0), (["b", "c"], 0.5)])
    assert [name for name, _ in fused] == ["b", "a", "c"]
    assert dict(fused) == pytest.approx({"b": 1 / 62 + 0.5 / 61, "a": 1 / 61, "c": 0.5 / 62})


async def test_the_exact_passage_is_found_first_in_the_real_corpus(corpus: World) -> None:
    """Search is asked for passages by their own words, by each half on its own and by both together."""
    wanted = [t for t in some(targets(corpus, forbidden("new_hire"))) if t.page in current_pages(corpus)]
    assert len(wanted) >= 10
    for weights in (Weights(keyword=0.0), Weights(vector=0.0, keyword=1.0), Weights()):
        first = 0
        for target in wanted:
            vector = (await corpus.embedder.embed([target.query]))[0]
            async with corpus.database.reading_as(PEOPLE["admin"]) as connection:
                hits = await search(connection, target.query, vector, weights=weights)
            first += hits[0].chunk_id == target.chunk
        assert first >= 0.8 * len(wanted), weights


def current_pages(world: World) -> set[str]:
    return {name for (name,) in world.sql("SELECT id FROM documents WHERE effective_to IS NULL")}
