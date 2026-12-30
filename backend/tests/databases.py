"""Throwaway databases on the test server. The first process to need a kind builds a template with the
project's own `setup` code: one with tables only, one with the whole corpus. The rest copy it."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql

from tests import PROCESS, RUN, SERVER

BACKEND = Path(__file__).resolve().parents[1]
EMPTY, CORPUS = f"{RUN}_empty", f"{RUN}_corpus"
_LOCK = 7_340_021  # any number, as long as every test process uses the same one


def url(name: str) -> str:
    return f"{SERVER}/{name}"


def as_role(database_url: str, role: str, password: str) -> str:
    scheme, rest = database_url.split("://", 1)
    return f"{scheme}://{role}:{password}@{rest.split('@', 1)[1]}"


@contextmanager
def server() -> Iterator[psycopg.Connection]:
    with psycopg.connect(url("postgres"), autocommit=True) as connection:
        yield connection


@contextmanager
def copy_of(template: str, name: str) -> Iterator[str]:
    """A new database made from a template, dropped at the end."""
    _build(template)
    full = f"{PROCESS}_{name}"
    with server() as connection:
        _copy(connection, template, full)
        # Nobody minds losing these on a power cut, so do not wait for the disk.
        connection.execute(sql.SQL("ALTER DATABASE {} SET synchronous_commit = off").format(sql.Identifier(full)))
    try:
        yield url(full)
    finally:
        with server() as connection:
            _drop(connection, full)


def drop_all_of_this_run() -> None:
    with server() as connection:
        for name in _names(connection):
            if name.startswith(RUN):
                _drop(connection, name)


def _build(template: str) -> None:
    with server() as connection:
        connection.execute("SELECT pg_advisory_lock(%s)", (_LOCK,))
        existing = _names(connection)
        if template in existing:
            return
        if EMPTY not in existing:
            _drop_abandoned(connection)
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(EMPTY)))
            _run_project_code(EMPTY, "-c", "from app.core.bootstrap import migrate; migrate()")
        if template == CORPUS:
            _copy(connection, EMPTY, CORPUS)
            _run_project_code(CORPUS, "-m", "app.cli", "setup")


def _run_project_code(database: str, *arguments: str) -> None:
    done = subprocess.run(  # noqa: S603 - our own interpreter and our own code
        [sys.executable, *arguments],
        cwd=BACKEND,
        env={**os.environ, "OWNER_DATABASE_URL": url(database)},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if done.returncode:
        raise RuntimeError(f"{' '.join(arguments)} failed:\n{done.stdout}\n{done.stderr}")


def _names(connection: psycopg.Connection) -> list[str]:
    found = connection.execute("SELECT datname FROM pg_database WHERE datname LIKE 'handbook_test_%'")
    return [name for (name,) in found]


def _copy(connection: psycopg.Connection, template: str, name: str) -> None:
    connection.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(name), sql.Identifier(template)))


def _drop(connection: psycopg.Connection, name: str) -> None:
    connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _drop_abandoned(connection: psycopg.Connection) -> None:
    """A killed run cannot clean up after itself. Its databases carry their start time in their name."""
    for name in _names(connection):
        started = name.removeprefix("handbook_test_").split("_")[0]
        if started.isdigit() and int(started) < time.time() - 3_600:
            _drop(connection, name)
