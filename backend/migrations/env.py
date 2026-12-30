"""Alembic runs as the owner role. The app and the worker connect as roles that own nothing."""

from alembic import context
from sqlalchemy import create_engine

from app.core.settings import settings

url = settings.owner_database_url.replace("postgresql://", "postgresql+psycopg://", 1)

with create_engine(url).connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
