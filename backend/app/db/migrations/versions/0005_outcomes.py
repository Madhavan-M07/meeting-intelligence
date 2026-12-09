"""decisions and action_items: meeting outcomes extracted after indexing (ADR 0006)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

action_item_status = postgresql.ENUM("open", "done", "dismissed", name="action_item_status")


def _common_columns(table: str) -> list[sa.Column[object] | sa.Constraint]:
    return [
        sa.Column(
            "id", postgresql.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("meeting_id", postgresql.UUID(), nullable=False),
        # Every outcome must cite the lines it came from (guardrail, ADR 0006)
        sa.Column("source_seqs", postgresql.ARRAY(sa.Integer()), nullable=False),
        sa.Column("start_s", postgresql.REAL(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=f"fk_{table}_meeting_id_meetings",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("cardinality(source_seqs) > 0", name=f"ck_{table}_cites_a_source"),
    ]


def upgrade() -> None:
    action_item_status.create(op.get_bind())

    op.create_table(
        "decisions",
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "made_by", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        *_common_columns("decisions"),
    )
    op.create_index("ix_decisions_meeting_id", "decisions", ["meeting_id"])

    op.create_table(
        "action_items",
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("owner", sa.Text(), nullable=True),
        sa.Column("due_text", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(name="action_item_status", create_type=False),
            server_default="open",
            nullable=False,
        ),
        *_common_columns("action_items"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_action_items_meeting_id", "action_items", ["meeting_id"])
    op.create_index("ix_action_items_owner_status", "action_items", ["owner", "status"])


def downgrade() -> None:
    op.drop_table("action_items")
    op.drop_table("decisions")
    action_item_status.drop(op.get_bind())
