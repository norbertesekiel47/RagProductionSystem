"""0005_version_to_integer

Revision ID: e9f8a7b6c5d4
Revises: d8e4f5a6b7c8
Create Date: 2026-06-07 00:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e9f8a7b6c5d4"
down_revision: str | Sequence[str] | None = "d8e4f5a6b7c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Drop existing defaults first (they're text and can't auto-cast to int)
    op.execute("ALTER TABLE documents ALTER COLUMN version DROP DEFAULT")
    op.execute("ALTER TABLE chunks ALTER COLUMN version DROP DEFAULT")

    # Convert documents.version from text to integer
    op.execute(
        "ALTER TABLE documents ALTER COLUMN version TYPE integer "
        "USING REPLACE(version, 'v', '')::integer"
    )
    op.execute(
        "ALTER TABLE documents ALTER COLUMN version SET DEFAULT 1"
    )

    # Convert chunks.version from text to integer
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN version TYPE integer "
        "USING REPLACE(version, 'v', '')::integer"
    )
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN version SET DEFAULT 1"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE documents ALTER COLUMN version DROP DEFAULT")
    op.execute("ALTER TABLE chunks ALTER COLUMN version DROP DEFAULT")

    op.execute(
        "ALTER TABLE documents ALTER COLUMN version TYPE text "
        "USING 'v' || version::text"
    )
    op.execute(
        "ALTER TABLE documents ALTER COLUMN version SET DEFAULT 'v1'"
    )

    op.execute(
        "ALTER TABLE chunks ALTER COLUMN version TYPE text "
        "USING 'v' || version::text"
    )
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN version SET DEFAULT 'v1'"
    )
