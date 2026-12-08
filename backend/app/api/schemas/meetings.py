from uuid import UUID

from pydantic import BaseModel

from app.domain.meeting import MeetingStatus
from app.services.ingestion import UploadedMeeting


class UploadResponse(BaseModel):
    id: UUID
    title: str
    status: MeetingStatus
    utterance_count: int
    speakers: list[str]
    duration_s: float

    @classmethod
    def from_uploaded(cls, uploaded: UploadedMeeting) -> "UploadResponse":
        meeting = uploaded.meeting
        return cls(
            id=meeting.id,
            title=meeting.title,
            status=meeting.status,
            utterance_count=uploaded.utterance_count,
            speakers=uploaded.speakers,
            duration_s=meeting.duration_s,
        )
