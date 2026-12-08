"""Voice to transcript. See docs/api.md, section 9, and ADR 0011."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.api.deps import get_settings, get_transcription_service
from app.api.errors import PROBLEM_JSON
from app.api.schemas.transcriptions import TranscriptionResponse
from app.config import Settings
from app.services.transcription import TranscriptionService

router = APIRouter(prefix="/api/v1/transcriptions", tags=["transcriptions"])

_PROBLEM: dict[str, Any] = {"content": {PROBLEM_JSON: {}}}


@router.post(
    "",
    response_model=TranscriptionResponse,
    responses={
        status.HTTP_413_CONTENT_TOO_LARGE: {
            "description": "Audio larger than the limit",
            **_PROBLEM,
        },
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {"description": "Not .mp3/.wav/.m4a", **_PROBLEM},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "No speech found", **_PROBLEM},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": "Transcription not configured, or the model is unavailable",
            **_PROBLEM,
        },
    },
)
async def transcribe_audio(
    file: Annotated[UploadFile, File(description="Recording: .mp3, .wav or .m4a")],
    service: Annotated[TranscriptionService, Depends(get_transcription_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TranscriptionResponse:
    """Turn a meeting recording into a draft transcript. Nothing is stored.

    Review the draft (e.g. rename "Speaker 1"), then upload it with `POST /api/v1/meetings`.
    Takes about as long as the model needs to listen: often 10-60 s.
    """
    # One byte past the limit: enough to detect "too large" without reading a huge file
    audio = await file.read(settings.max_audio_bytes + 1)
    return TranscriptionResponse.from_transcribed(
        await service.transcribe(audio, file.filename or "")
    )
