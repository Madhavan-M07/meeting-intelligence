"""SQLAlchemy ORM models mirroring docs/data-model.md. Repositories convert them to domain objects.

Only the tables used so far exist here. The rest arrive with the milestones that need them.
"""

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, JSONB, REAL, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Predictable constraint names, so migrations can refer to them
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

MEETING_STATUS = ENUM("processing", "ready", "failed", name="meeting_status", create_type=False)
SOURCE_FORMAT = ENUM("txt", "vtt", name="source_format", create_type=False)
MESSAGE_ROLE = ENUM("user", "assistant", name="message_role", create_type=False)
SUMMARY_STATUS = ENUM("pending", "ready", "failed", name="summary_status", create_type=False)
ACTION_ITEM_STATUS = ENUM("open", "done", "dismissed", name="action_item_status", create_type=False)

# Vector size of the embedding model (ADR 0002). A different model needs a migration and a re-index.
EMBEDDING_DIMENSION = 384


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class MeetingRow(Base):
    __tablename__ = "meetings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID, primary_key=True, server_default=text("gen_random_uuid()")
    )
    title: Mapped[str] = mapped_column(Text)
    meeting_date: Mapped[date | None] = mapped_column(Date)
    source_filename: Mapped[str] = mapped_column(Text)
    source_format: Mapped[str] = mapped_column(SOURCE_FORMAT)
    status: Mapped[str] = mapped_column(MEETING_STATUS, server_default="processing")
    error: Mapped[str | None] = mapped_column(Text)
    duration_s: Mapped[float] = mapped_column(REAL)
    summary: Mapped[str | None] = mapped_column(Text)
    topics: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    extraction_version: Mapped[str | None] = mapped_column(Text)
    summary_status: Mapped[str] = mapped_column(SUMMARY_STATUS, server_default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UtteranceRow(Base):
    __tablename__ = "utterances"
    __table_args__ = (
        UniqueConstraint("meeting_id", "seq"),
        Index("ix_utterances_meeting_speaker", "meeting_id", "speaker"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID, primary_key=True, server_default=text("gen_random_uuid()")
    )
    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID, ForeignKey("meetings.id", ondelete="CASCADE")
    )
    seq: Mapped[int] = mapped_column(Integer)  # 0-based order within the meeting
    speaker: Mapped[str] = mapped_column(Text)
    start_s: Mapped[float] = mapped_column(REAL)
    end_s: Mapped[float | None] = mapped_column(REAL)
    text: Mapped[str] = mapped_column(Text)


class ChunkRow(Base):
    """Retrieval unit: a window of consecutive utterances (ADR 0001), searchable two ways:
    by meaning (`embedding`, HNSW cosine index) and by keywords (`tsv`, GIN index). ADR 0003/0004.
    """

    __tablename__ = "chunks"
    __table_args__ = (
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index("ix_chunks_speakers", "speakers", postgresql_using="gin"),
        Index("ix_chunks_meeting", "meeting_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID, primary_key=True, server_default=text("gen_random_uuid()")
    )
    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID, ForeignKey("meetings.id", ondelete="CASCADE")
    )
    first_seq: Mapped[int] = mapped_column(Integer)
    last_seq: Mapped[int] = mapped_column(Integer)
    speakers: Mapped[list[str]] = mapped_column(ARRAY(Text))
    start_s: Mapped[float] = mapped_column(REAL)
    end_s: Mapped[float] = mapped_column(REAL)
    text: Mapped[str] = mapped_column(Text)  # "Speaker: text" lines, without the context header
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSION))
    embedding_model: Mapped[str] = mapped_column(Text)  # to detect when re-indexing is needed
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )


class ConversationRow(Base):
    """A saved chat (episodic memory). `updated_at` moves with every new message."""

    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_updated", "updated_at", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID, primary_key=True, server_default=text("gen_random_uuid()")
    )
    title: Mapped[str] = mapped_column(Text)
    scope_meeting_ids: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(UUID))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageRow(Base):
    __tablename__ = "messages"
    # Also the index for reading a conversation in order.
    __table_args__ = (UniqueConstraint("conversation_id", "position"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID, primary_key=True, server_default=text("gen_random_uuid()")
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID, ForeignKey("conversations.id", ondelete="CASCADE")
    )
    # Order within the conversation;
    # created_at can tie, because a question and its answer are saved together.
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(MESSAGE_ROLE)
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)  # assistant only
    answered: Mapped[bool | None] = mapped_column(Boolean)  # assistant only
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class _OutcomeColumns:
    """Shared by decisions and action items: every outcome cites its source lines (ADR 0006)."""

    id: Mapped[uuid.UUID] = mapped_column(
        UUID, primary_key=True, server_default=text("gen_random_uuid()")
    )
    meeting_id: Mapped[uuid.UUID] = mapped_column(
        UUID, ForeignKey("meetings.id", ondelete="CASCADE"), index=True
    )
    source_seqs: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    start_s: Mapped[float] = mapped_column(REAL)  # start of the first source line, for ordering
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DecisionRow(_OutcomeColumns, Base):
    __tablename__ = "decisions"
    __table_args__ = (CheckConstraint("cardinality(source_seqs) > 0", name="cites_a_source"),)

    made_by: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    # Declared after made_by: inside the class body this name hides sqlalchemy's text()
    text: Mapped[str] = mapped_column(Text)


class ActionItemRow(_OutcomeColumns, Base):
    __tablename__ = "action_items"
    __table_args__ = (
        CheckConstraint("cardinality(source_seqs) > 0", name="cites_a_source"),
        Index("ix_action_items_owner_status", "owner", "status"),
    )

    task: Mapped[str] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(Text)  # None when nobody was named
    due_text: Mapped[str | None] = mapped_column(Text)  # as said: "by Thursday"
    status: Mapped[str] = mapped_column(ACTION_ITEM_STATUS, server_default="open")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class QueryTraceRow(Base):
    """How one question was answered (observability); see app/domain/trace.py."""

    __tablename__ = "query_traces"

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True)
    # Forgetting a conversation removes its traces too: they hold the rewritten question.
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID, ForeignKey("messages.id", ondelete="CASCADE"), index=True
    )
    standalone_q: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(Text)
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB)  # {"meeting_ids": [...], "speaker"}
    retrieved: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)  # [{rank, chunk_id, ...}]
    outcome_lines: Mapped[int] = mapped_column(Integer)
    context_lines: Mapped[int] = mapped_column(Integer)
    models: Mapped[dict[str, Any]] = mapped_column(JSONB)  # {"answer": "gemini-..." | null}
    latency_ms: Mapped[dict[str, int]] = mapped_column(JSONB)  # {"route", "retrieve", ...}
    answered: Mapped[bool] = mapped_column(Boolean)
    citations: Mapped[int] = mapped_column(Integer)
    invalid_citations: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
