"""Use cases for meetings: list, detail, transcript, asking for a new summary, and deleting."""

from uuid import UUID

from app.domain.errors import MeetingNotFoundError, MeetingNotReadyError
from app.domain.meeting import (
    MeetingDetail,
    MeetingPage,
    MeetingStatus,
    SummaryStatus,
    speaker_stats,
)
from app.domain.transcript import UtterancePage
from app.services.ports import ConversationRepository, MeetingRepository, OutcomeRepository


class MeetingService:
    def __init__(
        self,
        meetings: MeetingRepository,
        outcomes: OutcomeRepository,
        conversations: ConversationRepository,
    ) -> None:
        self._meetings = meetings
        self._outcomes = outcomes
        self._conversations = conversations

    async def list_meetings(
        self, limit: int, cursor: str | None = None, title_query: str | None = None
    ) -> MeetingPage:
        """Newest first. Raises InvalidCursorError for a cursor this API did not produce."""
        query = title_query.strip() if title_query else None
        return await self._meetings.list_page(limit, cursor, query or None)

    async def get_meeting(self, meeting_id: UUID) -> MeetingDetail:
        """The meeting with talk-time stats per speaker and its decisions and action items.
        Raises MeetingNotFoundError.
        """
        meeting = await self._meetings.get(meeting_id)
        if meeting is None:
            raise MeetingNotFoundError(meeting_id)
        talk = await self._meetings.talk_time(meeting_id)
        outcomes = await self._outcomes.for_meeting(meeting_id)
        return MeetingDetail(meeting=meeting, speakers=speaker_stats(talk), outcomes=outcomes)

    async def list_utterances(
        self, meeting_id: UUID, from_seq: int, limit: int, text_query: str | None = None
    ) -> UtterancePage:
        """Transcript lines from `from_seq` on. Raises MeetingNotFoundError."""
        if await self._meetings.get(meeting_id) is None:
            raise MeetingNotFoundError(meeting_id)
        query = text_query.strip() if text_query else None
        return await self._meetings.utterances(meeting_id, from_seq, limit, query or None)

    async def request_summary(self, meeting_id: UUID) -> bool:
        """Mark the summary as pending, so it can be (re)written in the background. Returns
        False if one is already being written. Raises MeetingNotFoundError or MeetingNotReadyError.
        """
        meeting = await self._meetings.get(meeting_id)
        if meeting is None:
            raise MeetingNotFoundError(meeting_id)
        if meeting.status is not MeetingStatus.READY:
            raise MeetingNotReadyError(meeting_id)
        if meeting.summary_status is SummaryStatus.PENDING:
            return False
        await self._meetings.set_summary_status(meeting_id, SummaryStatus.PENDING)
        return True

    async def delete_meeting(self, meeting_id: UUID) -> None:
        """Delete the meeting with everything made from it (lines, search index, summary,
        outcomes) and the conversations about only this meeting, in one transaction.
        Raises MeetingNotFoundError.
        """
        if not await self._meetings.delete(meeting_id):
            raise MeetingNotFoundError(meeting_id)
        await self._conversations.delete_about_meeting(meeting_id)
