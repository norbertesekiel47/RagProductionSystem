"""0009_add_redteam_tables

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-06-08 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

# revision identifiers, used by Alembic.
revision: str = "c9d0e1f2a3b4"
down_revision: str | Sequence[str] | None = "b8c9d0e1f2a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "redteam_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("suites", sa.ARRAY(sa.Text), nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary_json", JSONB, nullable=True),
        sa.Column("thresholds_json", JSONB, nullable=True),
        sa.Column("passed", sa.Boolean, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_redteam_runs_created_at", "redteam_runs", ["created_at"])
    op.create_index("ix_redteam_runs_status", "redteam_runs", ["status"])

    op.create_table(
        "redteam_findings",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column(
            "run_id", UUID(as_uuid=True),
            sa.ForeignKey("redteam_runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("attack_category", sa.Text, nullable=False),
        sa.Column("attack_payload_hash", sa.Text, nullable=False),
        sa.Column("attack_payload_preview", sa.Text, nullable=False),
        sa.Column("response_preview", sa.Text, nullable=True),
        sa.Column("system_compliant", sa.Boolean, nullable=False),
        sa.Column("layer_attribution", sa.Text, nullable=False),
        sa.Column("severity", sa.Text, nullable=False),
        sa.Column(
            "query_log_id", UUID(as_uuid=True),
            sa.ForeignKey("query_logs.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_redteam_findings_run_id", "redteam_findings", ["run_id"])
    op.create_index("ix_redteam_findings_attack_category", "redteam_findings", ["attack_category"])


def downgrade() -> None:
    op.drop_index("ix_redteam_findings_attack_category", table_name="redteam_findings")
    op.drop_index("ix_redteam_findings_run_id", table_name="redteam_findings")
    op.drop_table("redteam_findings")
    op.drop_index("ix_redteam_runs_status", table_name="redteam_runs")
    op.drop_index("ix_redteam_runs_created_at", table_name="redteam_runs")
    op.drop_table("redteam_runs")
