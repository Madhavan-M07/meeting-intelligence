"""Read use cases for meetings: list and detail (next: transcript)."""

from uuid import UUID

from app.domain.errors import MeetingNotFoundError
from app.domain.meeting import MeetingDetail, MeetingPage, speaker_stats
from app.services.ports import MeetingRepository


class MeetingService:
    def __init__(self, meetings: MeetingRepository) -> None:
        self._meetings = meetings

    async def list_meetings(
        self, limit: int, cursor: str | None = None, title_query: str | None = None
    ) -> MeetingPage:
        """Newest first. Raises InvalidCursorError for a cursor this API did not produce."""
        query = title_query.strip() if title_query else None
        return await self._meetings.list_page(limit, cursor, query or None)

    async def get_meeting(self, meeting_id: UUID) -> MeetingDetail:
        """The meeting with talk-time stats per speaker. Raises MeetingNotFoundError."""
        meeting = await self._meetings.get(meeting_id)
        if meeting is None:
            raise MeetingNotFoundError(meeting_id)
        talk = await self._meetings.talk_time(meeting_id)
        return MeetingDetail(meeting=meeting, speakers=speaker_stats(talk))
