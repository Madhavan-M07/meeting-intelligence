"""Interfaces the services depend on. Implementations live in db/ and ai/ and satisfy these
structurally, so inner layers never import from services.
"""

from typing import Protocol
from uuid import UUID

from app.domain.meeting import Meeting, MeetingPage, MeetingStatus, NewMeeting, SpeakerTalkTime


class MeetingRepository(Protocol):
    async def add(self, new: NewMeeting) -> Meeting: ...

    async def get(self, meeting_id: UUID) -> Meeting | None: ...

    async def list_page(
        self, limit: int, cursor: str | None = None, title_query: str | None = None
    ) -> MeetingPage: ...

    async def talk_time(self, meeting_id: UUID) -> tuple[SpeakerTalkTime, ...]: ...

    async def set_status(
        self, meeting_id: UUID, status: MeetingStatus, error: str | None = None
    ) -> None: ...


class DatabaseProbe(Protocol):
    async def ping(self) -> None:
        """Raise DependencyUnavailableError if the database cannot be reached."""
        ...
