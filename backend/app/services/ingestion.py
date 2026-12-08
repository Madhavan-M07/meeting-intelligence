"""Upload use case: validate and parse a transcript, then store it with status `processing`.

Parsing is synchronous, so a broken file is rejected with line numbers and nothing is stored.
The slow work (extraction, chunking, embedding) is started separately once the meeting is stored.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import PurePath

from app.domain.errors import UploadTooLargeError
from app.domain.meeting import Meeting, NewMeeting
from app.ingestion.transcript_parser import parse_transcript
from app.services.ports import MeetingRepository


@dataclass(frozen=True, slots=True)
class UploadedMeeting:
    """The stored meeting plus facts about its transcript, for the upload response."""

    meeting: Meeting
    utterance_count: int
    speakers: list[str]


class IngestionService:
    def __init__(self, meetings: MeetingRepository, max_upload_bytes: int) -> None:
        self._meetings = meetings
        self._max_upload_bytes = max_upload_bytes

    async def upload(
        self,
        content: bytes,
        filename: str,
        title: str | None = None,
        meeting_date: date | None = None,
    ) -> UploadedMeeting:
        """Raises UploadTooLargeError, UnsupportedFileTypeError or TranscriptFormatError."""
        if len(content) > self._max_upload_bytes:
            raise UploadTooLargeError(self._max_upload_bytes)

        transcript = parse_transcript(content, filename)
        meeting = await self._meetings.add(
            NewMeeting(
                title=_title_or_filename(title, filename),
                meeting_date=meeting_date,
                source_filename=filename,
                transcript=transcript,
            )
        )
        return UploadedMeeting(
            meeting=meeting,
            utterance_count=len(transcript.utterances),
            speakers=transcript.speakers,
        )


def _title_or_filename(title: str | None, filename: str) -> str:
    """'beta-launch-sync.txt' becomes 'beta-launch-sync' when no title is given."""
    if title is not None and title.strip():
        return title.strip()
    return PurePath(filename).stem
