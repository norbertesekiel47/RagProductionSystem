"""0002_flesh_out_chunks_and_fix_types

Revision ID: b3a9c2d1e4f5
Revises: 6d4608248d62
Create Date: 2026-06-06 20:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3a9c2d1e4f5"
down_revision: str | Sequence[str] | None = "6d4608248d62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Drop the existing foreign-key constraint so we can alter both sides safely.
    op.drop_constraint("chunks_document_id_fkey", "chunks", type_="foreignkey")

    # Convert primary-key and self-referential columns to native PostgreSQL UUID.
    op.execute("ALTER TABLE documents ALTER COLUMN id TYPE uuid USING id::uuid")
    op.execute(
        "ALTER TABLE documents ALTER COLUMN superseded_by TYPE uuid USING superseded_by::uuid"
    )
    op.execute("ALTER TABLE chunks ALTER COLUMN id TYPE uuid USING id::uuid")
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN document_id TYPE uuid USING document_id::uuid"
    )

    # Re-create the foreign-key constraint.
    op.create_foreign_key(
        "chunks_document_id_fkey", "chunks", "documents", ["document_id"], ["id"]
    )

    # Convert embedding from plain text to pgvector(1536).
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(1536) USING embedding::vector(1536)"
    )

    # Composite index on documents for department + updated_at DESC (per architecture.md).
    op.create_index(
        "ix_documents_department_updated_at",
        "documents",
        ["department", sa.text("updated_at DESC")],
    )

    # B-tree index on chunks.document_id for fast FK look-ups.
    op.create_index("ix_chunks_document_id", "chunks", ["document_id"])

    # ivfflat index on chunks.embedding for cosine similarity.
    op.execute(
        "CREATE INDEX ix_chunks_embedding_ivfflat ON chunks "
        "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_embedding_ivfflat")
    op.drop_index("ix_chunks_document_id", table_name="chunks")
    op.drop_index(
        "ix_documents_department_updated_at", table_name="documents"
    )

    op.drop_constraint("chunks_document_id_fkey", "chunks", type_="foreignkey")

    op.execute(
        "ALTER TABLE chunks ALTER COLUMN embedding TYPE text USING embedding::text"
    )
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN document_id TYPE text USING document_id::text"
    )
    op.execute("ALTER TABLE chunks ALTER COLUMN id TYPE text USING id::text")
    op.execute(
        "ALTER TABLE documents ALTER COLUMN superseded_by TYPE text USING superseded_by::text"
    )
    op.execute("ALTER TABLE documents ALTER COLUMN id TYPE text USING id::text")

    op.create_foreign_key(
        "chunks_document_id_fkey", "chunks", "documents", ["document_id"], ["id"]
    )
