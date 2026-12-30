"""Create the database roles, run migrations and add the demo users. Safe to run again."""

from __future__ import annotations

from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

from app.core.settings import settings
from app.core.users import DEMO_USERS

BACKEND = Path(__file__).resolve().parents[2]


def create_roles() -> None:
    roles = {"rag_app": settings.app_role_password, "rag_worker": settings.worker_role_password}
    with psycopg.connect(settings.owner_database_url, autocommit=True) as connection:
        for role, password in roles.items():
            exists = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            verb = sql.SQL("ALTER ROLE" if exists else "CREATE ROLE")
            connection.execute(
                sql.SQL("{} {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
                    verb, sql.Identifier(role), sql.Literal(password.get_secret_value())
                )
            )


def add_users() -> None:
    with psycopg.connect(settings.owner_database_url) as connection:
        for sort, user in enumerate(DEMO_USERS):
            connection.execute(
                """INSERT INTO users (id, name, title, groups, is_admin, sort) VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (id) DO UPDATE SET name = excluded.name, title = excluded.title,
                       groups = excluded.groups, is_admin = excluded.is_admin, sort = excluded.sort""",
                (user.id, user.name, user.title, list(user.groups), user.is_admin, sort),
            )


def migrate() -> None:
    create_roles()
    command.upgrade(Config(BACKEND / "alembic.ini"), "head")
    add_users()
