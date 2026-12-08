"""Meeting endpoints. See docs/api.md, section 1."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from app.api.deps import get_ingestion_service, get_settings
from app.api.errors import PROBLEM_JSON
from app.api.schemas.meetings import UploadResponse
from app.config import Settings
from app.services.ingestion import IngestionService

MAX_TITLE_LENGTH = 200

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
