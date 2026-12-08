"""In-memory fakes for the service interfaces in app/services/ports.py. No database, no network."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.domain.meeting import Meeting, MeetingPage, MeetingStatus, NewMeeting, SpeakerTalkTime
from app.domain.transcript import Transcript


class FakeMeetingRepository:
    def __init__(self) -> None:
        self.meetings: dict[UUID, Meeting] = {}
        self.added: list[NewMeeting] = []
        self.transcripts: dict[UUID, Transcript] = {}

    async def add(self, new: NewMeeting) -> Meeting:
        now = datetime.now(UTC)
        meeting = Meeting(
            id=uuid4(),
            title=new.title,
            meeting_date=new.meeting_date,
            source_filename=new.source_filename,
            source_format=new.transcript.source_format,
            status=MeetingStatus.PROCESSING,
            error=None,
            duration_s=new.transcript.duration_s,
            speakers=tuple(new.transcript.speakers),
            summary=None,
            topics=(),
            created_at=now,
            updated_at=now,
        )
        self.meetings[meeting.id] = meeting
        self.transcripts[meeting.id] = new.transcript
        self.added.append(new)
        return meeting

    async def get(self, meeting_id: UUID) -> Meeting | None:
        return self.meetings.get(meeting_id)

    async def list_page(
        self, limit: int, cursor: str | None = None, title_query: str | None = None
    ) -> MeetingPage:
        matching = [
            m
            for m in self.meetings.values()
            if not title_query or title_query.lower() in m.title.lower()
        ]
        newest_first = sorted(matching, key=lambda m: m.created_at, reverse=True)
        return MeetingPage(items=tuple(newest_first[:limit]), next_cursor=None)

    async def talk_time(self, meeting_id: UUID) -> tuple[SpeakerTalkTime, ...]:
        totals: dict[str, tuple[float, int]] = {}
        for u in self.transcripts[meeting_id].utterances:
            seconds = (u.end_s if u.end_s is not None else u.start_s) - u.start_s
            spoken, count = totals.get(u.speaker, (0.0, 0))
            totals[u.speaker] = (spoken + seconds, count + 1)
        return tuple(SpeakerTalkTime(name, round(s, 1), n) for name, (s, n) in totals.items())

    async def set_status(
        self, meeting_id: UUID, status: MeetingStatus, error: str | None = None
    ) -> None:
        self.meetings[meeting_id] = replace(self.meetings[meeting_id], status=status, error=error)
