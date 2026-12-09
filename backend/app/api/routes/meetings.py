"""Meeting endpoints. See docs/api.md, sections 1-4, 4b and 4c."""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
    status,
)

from app.api.deps import (
    get_ingestion_service,
    get_meeting_processor,
    get_meeting_service,
    get_settings,
)
from app.api.errors import PROBLEM_JSON
from app.api.schemas.meetings import (
    MeetingDetailResponse,
    MeetingListResponse,
    UploadResponse,
    UtteranceListResponse,
)
from app.config import Settings
from app.services.ingestion import IngestionService
from app.services.meetings import MeetingService
from app.services.processing import MeetingProcessor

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
    processor: Annotated[MeetingProcessor, Depends(get_meeting_processor)],
    background: BackgroundTasks,
    response: Response,
    title: Annotated[str | None, Form(max_length=MAX_TITLE_LENGTH)] = None,
    meeting_date: Annotated[date | None, Form()] = None,
) -> UploadResponse:
    """Upload a transcript. It is parsed and stored now; indexing follows in the background.

    Poll `GET /api/v1/meetings/{id}` until `status` is `ready` (or `failed`, with `error`).
    """
    # Read one byte past the limit: enough to detect "too large" without loading a huge file
    content = await file.read(settings.max_upload_bytes + 1)
    uploaded = await service.upload(content, file.filename or "", title, meeting_date)
    # Runs after the response is sent, i.e. after the upload transaction has committed
    background.add_task(processor.process, uploaded.meeting.id)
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
    """One meeting with status, summary, talk time per speaker, decisions and action items.
    Polled while processing.
    """
    return MeetingDetailResponse.from_detail(await service.get_meeting(meeting_id))


@router.delete(
    "/{meeting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_404_NOT_FOUND: {"description": "No such meeting", **_PROBLEM}},
)
async def delete_meeting(
    meeting_id: UUID, service: Annotated[MeetingService, Depends(get_meeting_service)]
) -> Response:
    """Delete a meeting: its transcript, search index, summary, decisions and action items, and
    the saved conversations about only this meeting. Conversations across meetings are kept.
    """
    await service.delete_meeting(meeting_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{meeting_id}/summary",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MeetingDetailResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "No such meeting", **_PROBLEM},
        status.HTTP_409_CONFLICT: {"description": "Meeting is not ready", **_PROBLEM},
    },
)
async def write_summary(
    meeting_id: UUID,
    service: Annotated[MeetingService, Depends(get_meeting_service)],
    processor: Annotated[MeetingProcessor, Depends(get_meeting_processor)],
    background: BackgroundTasks,
) -> MeetingDetailResponse:
    """(Re)write the meeting's summary in the background, e.g. after it failed.

    Returns the meeting with `summary_status: pending`; poll `GET /api/v1/meetings/{id}`.
    If a summary is already being written, nothing new is started.
    """
    if await service.request_summary(meeting_id):
        background.add_task(processor.summarize, meeting_id)
    return MeetingDetailResponse.from_detail(await service.get_meeting(meeting_id))


@router.get(
    "/{meeting_id}/utterances",
    response_model=UtteranceListResponse,
    responses={status.HTTP_404_NOT_FOUND: {"description": "No such meeting", **_PROBLEM}},
)
async def list_utterances(
    meeting_id: UUID,
    service: Annotated[MeetingService, Depends(get_meeting_service)],
    from_seq: Annotated[
        int, Query(ge=0, description="First line to return; `next_cursor` of the previous page")
    ] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    q: Annotated[
        str | None, Query(max_length=MAX_TITLE_LENGTH, description="Text contains")
    ] = None,
) -> UtteranceListResponse:
    """Transcript lines in order. Use `from_seq` to load the lines around a cited one."""
    page = await service.list_utterances(meeting_id, from_seq, limit, q)
    return UtteranceListResponse.from_page(page)
