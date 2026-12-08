"""Read use cases for meetings: list (and, next, detail and transcript)."""

from app.domain.meeting import MeetingPage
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
