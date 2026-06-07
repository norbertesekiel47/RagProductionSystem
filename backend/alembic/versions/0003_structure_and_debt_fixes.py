"""0003_structure_and_debt_fixes

Revision ID: c5d7e3f2a1b4
Revises: b3a9c2d1e4f5
Create Date: 2026-06-07 00:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c5d7e3f2a1b4"
down_revision: str | Sequence[str] | None = "b3a9c2d1e4f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Convert documents.metadata_json from json to jsonb
    op.execute(
        "ALTER TABLE documents ALTER COLUMN metadata_json TYPE jsonb USING metadata_json::jsonb"
    )
    # Convert chunks.keywords from json to jsonb
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN keywords TYPE jsonb USING keywords::jsonb"
    )


def downgrade() -> None:
    # Revert chunks.keywords from jsonb to json
    op.execute(
        "ALTER TABLE chunks ALTER COLUMN keywords TYPE json USING keywords::json"
    )
    # Revert documents.metadata_json from jsonb to json
    op.execute(
        "ALTER TABLE documents ALTER COLUMN metadata_json TYPE json USING metadata_json::json"
    )
