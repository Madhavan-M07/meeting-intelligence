"""Meeting endpoints. See docs/api.md, sections 1-3."""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status

from app.api.deps import get_ingestion_service, get_meeting_service, get_settings
from app.api.errors import PROBLEM_JSON
from app.api.schemas.meetings import MeetingDetailResponse, MeetingListResponse, UploadResponse
from app.config import Settings
from app.services.ingestion import IngestionService
from app.services.meetings import MeetingService

MAX_TITLE_LENGTH = 200
# Pagination limits from docs/api.md (Conventions)
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

router = APIRouter(prefix="/api/v1/meetings", tags=["meetings"])

_PROBLEM: dict[str, Any] = {"content": {PROBLEM_JSON: {}}}


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=UploadResponse,
    responses={
        status.HTTP_413_CONTENT_TOO_LARGE: {"description": "File larger than 5 MB", **_PROBLEM},
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {"description": "Not .txt or .vtt", **_PROBLEM},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Transcript format errors, with line numbers",
            **_PROBLEM,
        },
    },
)
async def upload_meeting(
    file: Annotated[UploadFile, File(description="Transcript: .txt or .vtt, at most 5 MB")],
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
    title: Annotated[str | None, Form(max_length=MAX_TITLE_LENGTH)] = None,
    meeting_date: Annotated[date | None, Form()] = None,
) -> UploadResponse:
    """Upload a transcript. It is parsed now; summary and indexing follow in the background."""
    # Read one byte past the limit: enough to detect "too large" without loading a huge file
    content = await file.read(settings.max_upload_bytes + 1)
    uploaded = await service.upload(content, file.filename or "", title, meeting_date)
    response.headers["Location"] = f"{router.prefix}/{uploaded.meeting.id}"
    return UploadResponse.from_uploaded(uploaded)


@router.get(
    "",
    response_model=MeetingListResponse,
    responses={status.HTTP_400_BAD_REQUEST: {"description": "Invalid cursor", **_PROBLEM}},
)
async def list_meetings(
    service: Annotated[MeetingService, Depends(get_meeting_service)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(description="`next_cursor` from the previous page")] = None,
    q: Annotated[
        str | None, Query(max_length=MAX_TITLE_LENGTH, description="Title contains")
    ] = None,
) -> MeetingListResponse:
    """Meetings, newest first."""
    page = await service.list_meetings(limit, cursor, q)
    return MeetingListResponse.from_page(page)


@router.get(
    "/{meeting_id}",
    response_model=MeetingDetailResponse,
    responses={status.HTTP_404_NOT_FOUND: {"description": "No such meeting", **_PROBLEM}},
)
async def get_meeting(
    meeting_id: UUID, service: Annotated[MeetingService, Depends(get_meeting_service)]
) -> MeetingDetailResponse:
    """One meeting with status, summary and talk time per speaker. Polled while processing."""
    return MeetingDetailResponse.from_detail(await service.get_meeting(meeting_id))
