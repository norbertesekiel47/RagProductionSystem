"""0004_add_chunk_metadata_and_questions

Revision ID: d8e4f5a6b7c8
Revises: c5d7e3f2a1b4
Create Date: 2026-06-07 00:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d8e4f5a6b7c8"
down_revision: str | Sequence[str] | None = "c5d7e3f2a1b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Convert chunks.keywords from jsonb to text[]
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN keywords TYPE text[] USING NULL"
    )

    # Create chunk_questions table
    op.execute(
        """
        CREATE TABLE chunk_questions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            chunk_id UUID NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
            question TEXT NOT NULL,
            embedding vector(1536),
            created_at TIMESTAMPTZ DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_chunk_questions_chunk_id ON chunk_questions(chunk_id)"
    )
    op.execute(
        "CREATE INDEX ix_chunk_questions_embedding_ivfflat ON chunk_questions "
        "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunk_questions_embedding_ivfflat")
    op.execute("DROP INDEX IF EXISTS ix_chunk_questions_chunk_id")
    op.execute("DROP TABLE IF EXISTS chunk_questions")
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN keywords TYPE jsonb USING NULL"
    )
