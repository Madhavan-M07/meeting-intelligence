"""Meeting domain model: an uploaded transcript and its processing state."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from app.domain.transcript import SourceFormat, Transcript


class MeetingStatus(StrEnum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class NewMeeting:
    """What is stored when a transcript is uploaded, before any background processing."""

    title: str
    meeting_date: date | None
    source_filename: str
    transcript: Transcript


@dataclass(frozen=True, slots=True)
class Meeting:
    id: UUID
    title: str
    meeting_date: date | None
    source_filename: str
    source_format: SourceFormat
    status: MeetingStatus
    error: str | None  # set when status is FAILED
    duration_s: float
    speakers: tuple[str, ...]  # in order of first appearance
    summary: str | None  # filled by extraction
    topics: tuple[str, ...]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class MeetingPage:
    """One page of meetings, newest first. `next_cursor` is None on the last page."""

    items: tuple[Meeting, ...]
    next_cursor: str | None
