"""SQLAlchemy ORM models mirroring docs/data-model.md. Repositories convert them to domain objects.

Only the tables used so far exist here. The rest arrive with the milestones that need them.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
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
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, REAL, UUID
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
