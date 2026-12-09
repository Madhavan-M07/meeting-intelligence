"""Meeting domain model: an uploaded transcript and its processing state."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from app.domain.outcomes import MeetingOutcomes, NewActionItem, NewDecision
from app.domain.transcript import SourceFormat, Transcript


class MeetingStatus(StrEnum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class SummaryStatus(StrEnum):
    """The summary is written after the meeting is `ready`, so asking never waits for it."""

    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"  # the model failed, or the server restarted while writing it


@dataclass(frozen=True, slots=True)
class MeetingSummary:
    """What one model pass over a meeting produces (ADR 0006): a short overview, its main
    topics, and the decisions and action items, each citing its source lines.
    """

    text: str
    topics: tuple[str, ...]
    decisions: tuple[NewDecision, ...] = ()
    action_items: tuple[NewActionItem, ...] = ()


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
    summary: str | None  # filled after indexing; see summary_status
    topics: tuple[str, ...]
    summary_status: SummaryStatus
    created_at: datetime
    updated_at: datetime
    conversation_count: int = 0  # saved chats about this meeting (in their scope)


@dataclass(frozen=True, slots=True)
class MeetingPage:
    """One page of meetings, newest first. `next_cursor` is None on the last page."""

    items: tuple[Meeting, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class SpeakerTalkTime:
    """Raw per-speaker totals for one meeting, as stored."""

    name: str
    talk_time_s: float
    utterance_count: int


@dataclass(frozen=True, slots=True)
class SpeakerStats:
    name: str
    talk_time_s: float
    talk_time_pct: float  # share of all talk time in the meeting, 0-100, one decimal
    utterance_count: int


@dataclass(frozen=True, slots=True)
class MeetingDetail:
    meeting: Meeting
    speakers: tuple[SpeakerStats, ...]  # in order of first appearance
    outcomes: MeetingOutcomes = field(default_factory=MeetingOutcomes)


def speaker_stats(talk: Sequence[SpeakerTalkTime]) -> tuple[SpeakerStats, ...]:
    """Add each speaker's share of the total talk time. Keeps the input order."""
    total = sum(t.talk_time_s for t in talk)
    return tuple(
        SpeakerStats(
            name=t.name,
            talk_time_s=t.talk_time_s,
            talk_time_pct=round(100 * t.talk_time_s / total, 1) if total > 0 else 0.0,
            utterance_count=t.utterance_count,
        )
        for t in talk
    )
