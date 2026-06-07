"""0006_create_process_states

Revision ID: f1a2b3c4d5e6
Revises: e9f8a7b6c5d4
Create Date: 2026-06-07 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: str | Sequence[str] | None = "e9f8a7b6c5d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "process_states",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("query_log_id", UUID(as_uuid=True), nullable=False),
        sa.Column("agent_name", sa.Text, nullable=False),
        sa.Column("step", sa.Integer, nullable=False),
        sa.Column("input_json", JSONB, nullable=True),
        sa.Column("output_json", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_process_states_query_log_id", "process_states", ["query_log_id"])
    op.create_index("ix_process_states_query_log_id_step", "process_states", ["query_log_id", "step"])


def downgrade() -> None:
    op.drop_index("ix_process_states_query_log_id_step", table_name="process_states")
    op.drop_index("ix_process_states_query_log_id", table_name="process_states")
    op.drop_table("process_states")
