"""In-memory fakes for the service interfaces in app/services/ports.py. No database, no network."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.domain.meeting import Meeting, MeetingPage, MeetingStatus, NewMeeting


class FakeMeetingRepository:
    def __init__(self) -> None:
        self.meetings: dict[UUID, Meeting] = {}
        self.added: list[NewMeeting] = []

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
            summary=None,
            topics=(),
            created_at=now,
            updated_at=now,
        )
        self.meetings[meeting.id] = meeting
        self.added.append(new)
        return meeting

    async def get(self, meeting_id: UUID) -> Meeting | None:
        return self.meetings.get(meeting_id)

    async def list_page(self, limit: int, cursor: str | None = None) -> MeetingPage:
        newest_first = sorted(self.meetings.values(), key=lambda m: m.created_at, reverse=True)
        return MeetingPage(items=tuple(newest_first[:limit]), next_cursor=None)

    async def set_status(
        self, meeting_id: UUID, status: MeetingStatus, error: str | None = None
    ) -> None:
        self.meetings[meeting_id] = replace(self.meetings[meeting_id], status=status, error=error)
