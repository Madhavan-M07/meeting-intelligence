"""meetings and utterances

Revision ID: 0001
Revises:
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

meeting_status = postgresql.ENUM("processing", "ready", "failed", name="meeting_status")
source_format = postgresql.ENUM("txt", "vtt", name="source_format")


def upgrade() -> None:
    meeting_status.create(op.get_bind())
    source_format.create(op.get_bind())

    op.create_table(
        "meetings",
        sa.Column(
            "id", postgresql.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("meeting_date", sa.Date(), nullable=True),
        sa.Column("source_filename", sa.Text(), nullable=False),
        sa.Column(
            "source_format",
            postgresql.ENUM(name="source_format", create_type=False),
            nullable=False,
        ),
        sa.Column(
            "status",
            postgresql.ENUM(name="meeting_status", create_type=False),
            server_default="processing",
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("duration_s", postgresql.REAL(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column(
            "topics", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("extraction_version", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_meetings"),
    )

    op.create_table(
        "utterances",
        sa.Column(
            "id", postgresql.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("meeting_id", postgresql.UUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.Text(), nullable=False),
        sa.Column("start_s", postgresql.REAL(), nullable=False),
        sa.Column("end_s", postgresql.REAL(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_utterances"),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name="fk_utterances_meeting_id_meetings",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("meeting_id", "seq", name="uq_utterances_meeting_id_seq"),
    )
    op.create_index("ix_utterances_meeting_speaker", "utterances", ["meeting_id", "speaker"])


def downgrade() -> None:
    op.drop_index("ix_utterances_meeting_speaker", table_name="utterances")
    op.drop_table("utterances")
    op.drop_table("meetings")
    source_format.drop(op.get_bind())
    meeting_status.drop(op.get_bind())
