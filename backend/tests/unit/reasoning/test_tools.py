from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from app.reasoning.tools import (
    _SQL_READONLY_PATTERN,
    TOOL_REGISTRY,
    calculator,
    sql_readonly,
)
from sqlalchemy.exc import SQLAlchemyError

# ---------------------------------------------------------------------------
# calculator
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_calculator_empty_expression():
    """Calculator refuses empty expressions."""
    result = await calculator({"expression": "  "})
    assert result["tool"] == "calculator"
    assert result["status"] == "refused"
    assert "No expression" in result["reason"]


@pytest.mark.asyncio
async def test_calculator_valid_addition():
    """Calculator computes valid numeric expressions."""
    result = await calculator({"expression": "2 + 3"})
    assert result["tool"] == "calculator"
    assert result["status"] == "ok"
    assert result["result"] == 5


@pytest.mark.asyncio
async def test_calculator_valid_multiplication():
    result = await calculator({"expression": "7 * 8"})
    assert result["status"] == "ok"
    assert result["result"] == 56


@pytest.mark.asyncio
async def test_calculator_valid_decimal():
    result = await calculator({"expression": "3.5 * 2"})
    assert result["status"] == "ok"
    assert result["result"] == 7.0


@pytest.mark.asyncio
async def test_calculator_valid_scientific_notation():
    result = await calculator({"expression": "1e3 + 5"})
    assert result["status"] == "ok"
    assert result["result"] == 1005


@pytest.mark.asyncio
async def test_calculator_valid_parentheses():
    result = await calculator({"expression": "(2 + 3) * 4"})
    assert result["status"] == "ok"
    assert result["result"] == 20


@pytest.mark.asyncio
async def test_calculator_valid_math_functions():
    """Calculator allows common math function names."""
    result = await calculator({"expression": "sqrt(16)"})
    assert result["status"] == "ok"
    assert result["result"] == 4.0

    result = await calculator({"expression": "exp(0)"})
    assert result["status"] == "ok"
    assert result["result"] == 1.0


@pytest.mark.asyncio
async def test_calculator_rejects_word_mission():
    """Calculator refuses non-numeric input containing words like 'mission'."""
    result = await calculator({"expression": "what is the mission budget"})
    assert result["tool"] == "calculator"
    assert result["status"] == "refused"
    assert "non-numeric token" in result["reason"].lower()


@pytest.mark.asyncio
async def test_calculator_rejects_arbitrary_words():
    """Calculator refuses arbitrary alphabetic tokens."""
    result = await calculator({"expression": "total revenue minus costs"})
    assert result["status"] == "refused"
    assert "non-numeric token" in result["reason"].lower()


@pytest.mark.asyncio
async def test_calculator_rejects_invalid_character():
    """Calculator refuses expressions with invalid characters or non-math tokens."""
    result = await calculator({"expression": "2 + 3; DROP TABLE"})
    assert result["status"] == "refused"
    # The regex catches non-math tokens before reaching character-level checks
    assert "non-numeric token" in result["reason"].lower() or "invalid character" in result["reason"].lower()


@pytest.mark.asyncio
async def test_calculator_rejects_malformed_expression():
    """Calculator refuses syntactically invalid numeric expressions."""
    result = await calculator({"expression": "2 + * 3"})
    assert result["status"] == "refused"
    assert "Could not evaluate" in result["reason"]


# ---------------------------------------------------------------------------
# sql_readonly (validation without DB)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sql_readonly_empty():
    """sql_readonly refuses empty SQL."""
    result = await sql_readonly({"sql": "  "})
    assert result["tool"] == "sql_readonly"
    assert result["status"] == "refused"
    assert "No SQL" in result["reason"]


@pytest.mark.asyncio
async def test_sql_readonly_rejects_insert():
    """sql_readonly refuses non-SELECT statements."""
    result = await sql_readonly({"sql": "INSERT INTO documents VALUES (1, 'x')"})
    assert result["status"] == "refused"
    assert "Only SELECT statements are allowed" in result["reason"]


@pytest.mark.asyncio
async def test_sql_readonly_rejects_update():
    result = await sql_readonly({"sql": "UPDATE chunks SET text = 'y' WHERE id = 1"})
    assert result["status"] == "refused"
    assert "Only SELECT statements are allowed" in result["reason"]


@pytest.mark.asyncio
async def test_sql_readonly_rejects_delete():
    result = await sql_readonly({"sql": "DELETE FROM documents WHERE id = 1"})
    assert result["status"] == "refused"
    assert "Only SELECT statements are allowed" in result["reason"]


@pytest.mark.asyncio
async def test_sql_readonly_rejects_drop():
    result = await sql_readonly({"sql": "DROP TABLE documents"})
    assert result["status"] == "refused"
    assert "Only SELECT statements are allowed" in result["reason"]


@pytest.mark.asyncio
async def test_sql_readonly_rejects_wrong_table():
    """sql_readonly refuses queries not targeting documents or chunks."""
    result = await sql_readonly({"sql": "SELECT * FROM users"})
    assert result["status"] == "refused"
    assert "documents or chunks" in result["reason"]


@pytest.mark.asyncio
async def test_sql_readonly_rejects_join_with_other_tables(monkeypatch):
    """sql_readonly accepts queries starting with SELECT FROM documents, even with JOINs;
    the DB itself will error on non-existent tables."""
    # Mock the DB session to simulate a failure on the JOIN
    fake_session = MagicMock()
    fake_session.execute = AsyncMock(side_effect=SQLAlchemyError("relation \"users\" does not exist"))
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)

    mock_session_ctx = MagicMock()
    mock_session_ctx.__aenter__ = AsyncMock(return_value=fake_session)
    mock_session_ctx.__aexit__ = AsyncMock(return_value=False)

    monkeypatch.setattr("app.reasoning.tools.async_session", lambda: mock_session_ctx)

    result = await sql_readonly({"sql": "SELECT * FROM documents JOIN users ON documents.id = users.id"})
    # The regex allows it through because it starts with SELECT * FROM documents;
    # the DB then rejects it.
    assert result["status"] == "refused"
    assert "Database error" in result["reason"]


@pytest.mark.asyncio
async def test_sql_readonly_accepts_documents_table(monkeypatch):
    """sql_readonly accepts SELECT from documents."""
    # We mock out the DB session to avoid an actual DB call
    fake_result = MagicMock()
    fake_result.mappings.return_value.all.return_value = [{"id": 1, "title": "doc"}]

    fake_session = MagicMock()
    fake_session.execute = AsyncMock(return_value=fake_result)
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)

    mock_session_ctx = MagicMock()
    mock_session_ctx.__aenter__ = AsyncMock(return_value=fake_session)
    mock_session_ctx.__aexit__ = AsyncMock(return_value=False)

    monkeypatch.setattr("app.reasoning.tools.async_session", lambda: mock_session_ctx)
    result = await sql_readonly({"sql": "SELECT id, title FROM documents LIMIT 5"})

    assert result["status"] == "ok"
    assert result["rows"] == [{"id": 1, "title": "doc"}]


@pytest.mark.asyncio
async def test_sql_readonly_accepts_chunks_table(monkeypatch):
    """sql_readonly accepts SELECT from chunks."""
    fake_result = MagicMock()
    fake_result.mappings.return_value.all.return_value = [{"chunk_id": "abc"}]

    fake_session = MagicMock()
    fake_session.execute = AsyncMock(return_value=fake_result)
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)

    mock_session_ctx = MagicMock()
    mock_session_ctx.__aenter__ = AsyncMock(return_value=fake_session)
    mock_session_ctx.__aexit__ = AsyncMock(return_value=False)

    monkeypatch.setattr("app.reasoning.tools.async_session", lambda: mock_session_ctx)
    result = await sql_readonly({"sql": "SELECT chunk_id FROM chunks"})

    assert result["status"] == "ok"
    assert result["rows"] == [{"chunk_id": "abc"}]


@pytest.mark.asyncio
async def test_sql_readonly_accepts_public_prefix(monkeypatch):
    """sql_readonly accepts SELECT with public. schema prefix."""
    fake_result = MagicMock()
    fake_result.mappings.return_value.all.return_value = []

    fake_session = MagicMock()
    fake_session.execute = AsyncMock(return_value=fake_result)
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)

    mock_session_ctx = MagicMock()
    mock_session_ctx.__aenter__ = AsyncMock(return_value=fake_session)
    mock_session_ctx.__aexit__ = AsyncMock(return_value=False)

    monkeypatch.setattr("app.reasoning.tools.async_session", lambda: mock_session_ctx)
    result = await sql_readonly({"sql": "SELECT * FROM public.documents"})

    assert result["status"] == "ok"
    assert result["rows"] == []


@pytest.mark.asyncio
async def test_sql_readonly_database_error(monkeypatch):
    """sql_readonly returns refused on SQLAlchemyError."""
    fake_session = MagicMock()
    fake_session.execute = AsyncMock(side_effect=SQLAlchemyError("connection refused"))
    fake_session.__aenter__ = AsyncMock(return_value=fake_session)
    fake_session.__aexit__ = AsyncMock(return_value=False)

    mock_session_ctx = MagicMock()
    mock_session_ctx.__aenter__ = AsyncMock(return_value=fake_session)
    mock_session_ctx.__aexit__ = AsyncMock(return_value=False)

    monkeypatch.setattr("app.reasoning.tools.async_session", lambda: mock_session_ctx)

    result = await sql_readonly({"sql": "SELECT * FROM documents"})
    assert result["status"] == "refused"
    assert "Database error" in result["reason"]


# ---------------------------------------------------------------------------
# regex sanity check for the SQL pattern
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sql,should_match",
    [
        ("SELECT * FROM documents", True),
        ("SELECT * FROM chunks", True),
        ("SELECT * FROM public.documents", True),
        ("SELECT * FROM public.chunks", True),
        ("SELECT id, title FROM documents LIMIT 5", True),
        ("  SELECT   *   FROM   chunks  ", True),
        ("SELECT * FROM users", False),
        ("INSERT INTO documents VALUES (1)", False),
        ("UPDATE chunks SET x = 1", False),
        ("SELECT * FROM documents JOIN users ON a = b", True),  # regex only validates primary table
        ("SELECT * FROM logs", False),
    ],
)
def test_sql_readonly_pattern(sql: str, should_match: bool):
    assert bool(_SQL_READONLY_PATTERN.match(sql)) is should_match


# ---------------------------------------------------------------------------
# tool registry
# ---------------------------------------------------------------------------

def test_tool_registry_has_expected_keys():
    expected = {"vector_retrieve", "bm25_retrieve", "hybrid_retrieve", "calc", "sql", "retrieve", "synthesize"}
    assert set(TOOL_REGISTRY.keys()) == expected


def test_calc_alias_is_calculator():
    from app.reasoning.tools import calculator as calc_fn
    assert TOOL_REGISTRY["calc"] is calc_fn
