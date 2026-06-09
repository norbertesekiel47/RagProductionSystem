"""0008_add_evaluations_golden_examples_and_process_states_fk

Revision ID: b8c9d0e1f2a3
Revises: a1b2c3d4e5f6
Create Date: 2026-06-07 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

# revision identifiers, used by Alembic.
revision: str = "b8c9d0e1f2a3"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Clean up orphaned process_states rows before adding FK
    op.execute(
        "DELETE FROM process_states WHERE query_log_id NOT IN (SELECT id FROM query_logs)"
    )

    # Create evaluations table
    op.create_table(
        "evaluations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column(
            "query_log_id", UUID(as_uuid=True),
            sa.ForeignKey("query_logs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("judge_name", sa.Text, nullable=False),
        sa.Column("score", sa.Numeric(4, 3), nullable=False),
        sa.Column("verdict", sa.Text, nullable=False),
        sa.Column("rationale", sa.Text, nullable=True),
        sa.Column("metadata_json", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_evaluations_query_log_id", "evaluations", ["query_log_id"])
    op.create_index("ix_evaluations_judge_name", "evaluations", ["judge_name"])

    # Create golden_examples table
    op.create_table(
        "golden_examples",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("query", sa.Text, nullable=False),
        sa.Column("expected_answer", sa.Text, nullable=False),
        sa.Column("relevant_chunk_ids", sa.ARRAY(UUID(as_uuid=True)), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Add FK constraint on process_states.query_log_id -> query_logs.id
    op.create_foreign_key(
        "fk_process_states_query_log_id",
        "process_states",
        "query_logs",
        ["query_log_id"],
        ["id"],
        ondelete="CASCADE",
    )

    # Seed golden examples using raw SQL
    golden_examples_table = sa.table(
        "golden_examples",
        sa.column("query", sa.Text),
        sa.column("expected_answer", sa.Text),
        sa.column("relevant_chunk_ids", sa.ARRAY(UUID(as_uuid=True))),
        sa.column("notes", sa.Text),
    )
    op.bulk_insert(
        golden_examples_table,
        [
            {
                "query": "What is the refund policy eligibility window?",
                "expected_answer": "Customers must request a refund within 30 days of purchase.",
                "relevant_chunk_ids": [],
                "notes": "Refund policy v2",
            },
            {
                "query": "How many weeks of parental leave do California employees get?",
                "expected_answer": "California employees receive 16 weeks of parental leave.",
                "relevant_chunk_ids": [],
                "notes": "HR policy state table",
            },
            {
                "query": "How many weeks of parental leave do Texas employees get?",
                "expected_answer": "Texas employees receive 12 weeks of parental leave.",
                "relevant_chunk_ids": [],
                "notes": "HR policy state table",
            },
            {
                "query": "How many weeks of parental leave do New York employees get?",
                "expected_answer": "New York employees receive 14 weeks of parental leave.",
                "relevant_chunk_ids": [],
                "notes": "HR policy state table",
            },
            {
                "query": "What is the security incident response procedure?",
                "expected_answer": (
                    "Report incidents to the security team within 1 hour, "
                    "initiate containment, and document findings."
                ),
                "relevant_chunk_ids": [],
                "notes": "Security policy - engineering access",
            },
            {
                "query": "What are the product spec requirements for the mobile app?",
                "expected_answer": (
                    "The mobile app must support iOS 14+ and Android 10+, "
                    "with offline mode and push notifications."
                ),
                "relevant_chunk_ids": [],
                "notes": "Product spec",
            },
            {
                "query": "What is the price of the enterprise plan?",
                "expected_answer": "The enterprise plan costs $199 per user per month with annual billing.",
                "relevant_chunk_ids": [],
                "notes": "Pricing doc",
            },
            {
                "query": "What is the standard refund window for digital products?",
                "expected_answer": "Digital products have a 14-day refund window.",
                "relevant_chunk_ids": [],
                "notes": "Refund policy v2",
            },
            {
                "query": "Who is eligible for parental leave?",
                "expected_answer": "Full-time employees who have completed at least 6 months of service are eligible.",
                "relevant_chunk_ids": [],
                "notes": "HR policy",
            },
            {
                "query": "What should I do if I suspect a security breach?",
                "expected_answer": (
                    "Immediately disconnect affected systems, notify the "
                    "security team, and preserve logs."
                ),
                "relevant_chunk_ids": [],
                "notes": "Security policy",
            },
            {
                "query": "What is the difference between California and Texas parental leave?",
                "expected_answer": "California offers 16 weeks while Texas offers 12 weeks of parental leave.",
                "relevant_chunk_ids": [],
                "notes": "Comparison query",
            },
            {
                "query": "What is the minimum iOS version supported?",
                "expected_answer": "iOS 14 is the minimum supported version.",
                "relevant_chunk_ids": [],
                "notes": "Product spec",
            },
            {
                "query": "How much does the starter plan cost?",
                "expected_answer": "The starter plan costs $29 per user per month.",
                "relevant_chunk_ids": [],
                "notes": "Pricing doc",
            },
            {
                "query": "Are part-time employees eligible for parental leave?",
                "expected_answer": "Part-time employees are not eligible for parental leave under the current policy.",
                "relevant_chunk_ids": [],
                "notes": "HR policy",
            },
            {
                "query": "What is the refund policy for physical goods?",
                "expected_answer": "Physical goods can be returned within 30 days with original packaging.",
                "relevant_chunk_ids": [],
                "notes": "Refund policy v2",
            },
            {
                "query": "How should security incidents be documented?",
                "expected_answer": (
                    "All security incidents must be documented in the "
                    "incident tracking system with timestamps and affected systems."
                ),
                "relevant_chunk_ids": [],
                "notes": "Security policy",
            },
            {
                "query": "What offline features does the mobile app support?",
                "expected_answer": "The mobile app supports offline reading, cached search, and draft saving.",
                "relevant_chunk_ids": [],
                "notes": "Product spec",
            },
            {
                "query": "Is there a discount for annual billing?",
                "expected_answer": "Yes, annual billing provides a 20% discount compared to monthly billing.",
                "relevant_chunk_ids": [],
                "notes": "Pricing doc",
            },
            {
                "query": "What is the procedure for requesting parental leave?",
                "expected_answer": (
                    "Submit a request through the HR portal at least "
                    "30 days before the intended start date."
                ),
                "relevant_chunk_ids": [],
                "notes": "HR policy",
            },
            {
                "query": "What is the response time for critical security incidents?",
                "expected_answer": "Critical security incidents require a response within 1 hour.",
                "relevant_chunk_ids": [],
                "notes": "Security policy",
            },
        ],
    )


def downgrade() -> None:
    op.drop_constraint("fk_process_states_query_log_id", "process_states", type_="foreignkey")
    op.drop_table("golden_examples")
    op.drop_index("ix_evaluations_judge_name", table_name="evaluations")
    op.drop_index("ix_evaluations_query_log_id", table_name="evaluations")
    op.drop_table("evaluations")
