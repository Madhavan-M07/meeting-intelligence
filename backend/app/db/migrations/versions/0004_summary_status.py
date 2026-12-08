"""meetings.summary_status: the summary is written after indexing (ADR 0006)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

summary_status = postgresql.ENUM("pending", "ready", "failed", name="summary_status")


def upgrade() -> None:
    summary_status.create(op.get_bind())
    op.add_column(
        "meetings",
        sa.Column(
            "summary_status",
            postgresql.ENUM(name="summary_status", create_type=False),
            server_default="pending",
            nullable=False,
        ),
    )
    # Meetings from before this migration have no summary and nothing writing one: mark them
    # failed, so the UI offers to write it instead of waiting forever.
    op.execute(
        "UPDATE meetings SET summary_status = CASE WHEN summary IS NULL THEN 'failed' "
        "ELSE 'ready' END::summary_status WHERE status <> 'processing'"
    )


def downgrade() -> None:
    op.drop_column("meetings", "summary_status")
    summary_status.drop(op.get_bind())
