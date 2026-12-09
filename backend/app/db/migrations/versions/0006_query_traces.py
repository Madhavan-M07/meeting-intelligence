"""query_traces: one row per answered question (observability)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "query_traces",
        sa.Column("id", postgresql.UUID(), nullable=False),
        sa.Column("message_id", postgresql.UUID(), nullable=False),
        sa.Column("standalone_q", sa.Text(), nullable=False),
        sa.Column("route", sa.Text(), nullable=False),
        sa.Column("filters", postgresql.JSONB(), nullable=False),
        sa.Column("retrieved", postgresql.JSONB(), nullable=False),
        sa.Column("outcome_lines", sa.Integer(), nullable=False),
        sa.Column("context_lines", sa.Integer(), nullable=False),
        sa.Column("models", postgresql.JSONB(), nullable=False),
        sa.Column("latency_ms", postgresql.JSONB(), nullable=False),
        sa.Column("answered", sa.Boolean(), nullable=False),
        sa.Column("citations", sa.Integer(), nullable=False),
        sa.Column("invalid_citations", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_query_traces"),
        # Forgetting a conversation removes its traces too: they hold the rewritten question.
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name="fk_query_traces_message_id_messages",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_query_traces_message_id", "query_traces", ["message_id"])
    op.create_index("ix_query_traces_created_at", "query_traces", ["created_at"])


def downgrade() -> None:
    op.drop_table("query_traces")
