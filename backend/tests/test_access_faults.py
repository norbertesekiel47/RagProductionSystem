"""Two questions about the access check itself. Does it fail when a policy is loosened? And can the app's
role get around a policy, or start up as a role that could?"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
import pytest

from app.core.db import Database, rows
from app.core.settings import settings
from tests import PROCESS, databases, pages
from tests.databases import as_role
from tests.fakes import CorpusEmbedder
from tests.leaks import forbidden, leaks
from tests.read_paths import READ_PATHS, targets
from tests.world import PEOPLE, World, open_world

pytestmark = pytest.mark.usefixtures("no_limits")


def open_to_all(table: str, policy: str) -> str:
    return f"DROP POLICY {policy} ON {table}; CREATE POLICY {policy} ON {table} FOR SELECT TO rag_app USING (true);"


PAGES_OPEN = open_to_all("documents", "read_documents")
PASSAGES_OPEN = open_to_all("chunks", "read_chunks")
WORDS_OPEN = open_to_all("chunk_terms", "read_terms")


@pytest.mark.parametrize(
    ("fault", "paths"),
    [
        (PAGES_OPEN, ["get_documents", "get_each_document", "list_versions"]),
        ("ALTER TABLE documents DISABLE ROW LEVEL SECURITY", ["get_documents", "get_each_document"]),
        (PASSAGES_OPEN, ["get_runs"]),
        (open_to_all("runs", "own_runs"), ["get_runs"]),
        (PAGES_OPEN + PASSAGES_OPEN + WORDS_OPEN, list(READ_PATHS)),
        ("UPDATE users SET groups = groups || '{people}' WHERE id = 'new_hire'", ["get_documents", "load_by_id"]),
    ],
    ids=["pages open", "pages unprotected", "passages open", "runs open", "everything open", "extra group"],
)
async def test_the_access_check_goes_red_when_a_rule_is_loosened(fault: str, paths: list[str]) -> None:
    with databases.copy_of(databases.CORPUS, "fault") as url:
        async with open_world(url, CorpusEmbedder()) as broken:
            wanted = targets(broken, forbidden("new_hire"))
            broken.sql(fault)
            for path in paths:
                assert leaks("new_hire", await READ_PATHS[path](broken, "new_hire", wanted)) != [], path


async def test_a_dropped_policy_closes_the_table_instead_of_opening_it() -> None:
    with databases.copy_of(databases.CORPUS, "fault") as url:
        async with open_world(url, CorpusEmbedder()) as broken:
            broken.sql("DROP POLICY read_documents ON documents")
            async with broken.database.reading_as(PEOPLE["admin"]) as connection:
                assert await rows(connection, "SELECT id FROM documents") == []


# ---------------------------------------------------------------- the app's role


@pytest.mark.parametrize(
    "attempt",
    [
        "SET row_security = off; SELECT * FROM documents",
        "SET ROLE rag_worker",
        "RESET ROLE; ALTER TABLE documents DISABLE ROW LEVEL SECURITY",
        "DROP POLICY read_documents ON documents",
        "CREATE POLICY mine ON documents FOR SELECT TO rag_app USING (true)",
        "UPDATE users SET groups = '{people}' WHERE id = 'new_hire'",
        "UPDATE documents SET groups = '{everyone}'",
        "INSERT INTO chunk_terms (lexeme, chunk_id, tf, groups) VALUES ('a', 'b', 1, '{everyone}')",
        "CREATE FUNCTION current_user_groups() RETURNS text[] LANGUAGE sql AS $$ SELECT '{people}'::text[] $$",
        "UPDATE runs SET chunk_ids = '{}'",
    ],
)
async def test_the_app_role_cannot_get_around_the_policies(corpus: World, attempt: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with corpus.database.reading_as(PEOPLE["new_hire"]) as connection:
            await connection.execute(attempt.encode())


async def test_nobody_can_save_a_run_or_a_step_in_someone_elses_name(corpus: World) -> None:
    insert = """INSERT INTO runs (id, user_id, question, mode, model, status)
                VALUES (gen_random_uuid(), 'admin', 'hello', 'agent', 'test', 'verified')"""
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        async with corpus.database.reading_as(PEOPLE["new_hire"]) as connection:
            await connection.execute(insert.encode())


async def test_every_table_the_app_can_read_is_protected_or_known_to_hold_no_page_text(corpus: World) -> None:
    """A new table with no policy would be readable by everyone. This makes that a decision, not a slip."""
    unprotected = corpus.sql(
        """SELECT relname FROM pg_class
            WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p', 'v', 'm')
              AND has_table_privilege('rag_app', oid, 'SELECT') AND NOT relrowsecurity"""
    )
    assert {name for (name,) in unprotected} == {"users", "spend", "request_counts"}


async def test_functions_that_step_over_the_policies_are_the_known_ones(corpus: World) -> None:
    definers = corpus.sql("SELECT proname FROM pg_proc WHERE prosecdef AND pronamespace = 'public'::regnamespace")
    # close_history changes pages, and only ever to fewer readers: see test_ingest_store.py.
    known = {"current_user_groups", "current_user_is_admin", "pages_per_group", "close_history"}
    assert {name for (name,) in definers} == known


# ---------------------------------------------------------------- startup


@contextmanager
def temporary_role(world: World, rights: str) -> Iterator[str]:
    """A role that belongs to the whole server, so its name is unique and it is dropped again."""
    name = f"{PROCESS}_role"
    world.sql(f"CREATE ROLE {name} LOGIN PASSWORD 'test' {rights}")
    try:
        yield name
    finally:
        world.sql(f"DROP OWNED BY {name}; DROP ROLE {name}")


async def starts(url: str) -> bool:
    database = Database(url)
    try:
        await database.open()
    except RuntimeError:
        return False
    finally:
        await database.close()
    return True


async def test_starts_as_the_app_role(empty: World) -> None:
    assert await starts(settings.app_database_url)


async def test_refuses_to_start_as_the_owner(empty: World) -> None:
    assert not await starts(empty.url)


async def test_refuses_to_start_as_a_role_that_bypasses_policies(empty: World) -> None:
    with temporary_role(empty, "BYPASSRLS") as role:
        assert not await starts(as_role(empty.url, role, "test"))


async def test_refuses_to_start_as_a_role_that_owns_a_table(empty: World) -> None:
    with temporary_role(empty, "") as role:
        empty.sql(f"CREATE TABLE notes (id int); ALTER TABLE notes OWNER TO {role}")
        assert not await starts(as_role(empty.url, role, "test"))


async def test_refuses_to_start_as_a_member_of_the_role_that_owns_the_pages(small: World) -> None:
    """Postgres treats a member of the owning role as the owner, so the policies would not bind it."""
    with temporary_role(small, "") as role:
        (owner,) = small.sql("SELECT relowner::regrole::text FROM pg_class WHERE relname = 'documents'")[0]
        small.sql(f"GRANT {owner} TO {role}")
        member = as_role(small.url, role, "test")
        with psycopg.connect(member) as connection:
            seen = connection.execute("SELECT count(*) FROM documents").fetchone()
        assert seen == (len(pages.ALL),), "with nobody signed in, this role reads every page"
        assert not await starts(member)
