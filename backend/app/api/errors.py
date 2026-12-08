"""Turns domain errors into RFC 9457 problem responses (`application/problem+json`).

This is the only place that decides which HTTP status a domain error gets. See docs/api.md.
"""

import logging
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.domain.errors import (
    ConversationNotFoundError,
    DependencyUnavailableError,
    DomainError,
    InvalidCursorError,
    MeetingNotFoundError,
    MeetingNotReadyError,
    NoSpeechFoundError,
    TranscriptFormatError,
    UnreadableAudioError,
    UnsupportedFileTypeError,
    UploadTooLargeError,
)

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"
_TYPE_BASE = "https://meeting-intelligence/errors/"


@dataclass(frozen=True, slots=True)
class _ProblemKind:
    status: int
    slug: str
    title: str


_KINDS: dict[type[DomainError], _ProblemKind] = {
    TranscriptFormatError: _ProblemKind(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "transcript-format", "Transcript format is invalid"
    ),
    UnsupportedFileTypeError: _ProblemKind(
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "unsupported-file-type", "Unsupported file type"
    ),
    UploadTooLargeError: _ProblemKind(
        status.HTTP_413_CONTENT_TOO_LARGE, "upload-too-large", "File is too large"
    ),
    MeetingNotFoundError: _ProblemKind(
        status.HTTP_404_NOT_FOUND, "meeting-not-found", "Meeting not found"
    ),
    MeetingNotReadyError: _ProblemKind(
        status.HTTP_409_CONFLICT, "meeting-not-ready", "Meeting is not ready"
    ),
    NoSpeechFoundError: _ProblemKind(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "no-speech", "No speech found"
    ),
    UnreadableAudioError: _ProblemKind(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "unreadable-audio", "Audio file cannot be read"
    ),
    ConversationNotFoundError: _ProblemKind(
        status.HTTP_404_NOT_FOUND, "conversation-not-found", "Conversation not found"
    ),
    InvalidCursorError: _ProblemKind(
        status.HTTP_400_BAD_REQUEST, "invalid-cursor", "Invalid pagination cursor"
    ),
    DependencyUnavailableError: _ProblemKind(
        status.HTTP_503_SERVICE_UNAVAILABLE, "dependency-unavailable", "Service unavailable"
    ),
}
_UNMAPPED = _ProblemKind(status.HTTP_500_INTERNAL_SERVER_ERROR, "internal", "Internal error")


def problem_body(error: DomainError) -> dict[str, Any]:
    """The JSON body for a domain error. Pure, so it can be tested without HTTP."""
    kind = _KINDS.get(type(error), _UNMAPPED)
    body: dict[str, Any] = {
        "type": _TYPE_BASE + kind.slug,
        "title": kind.title,
        "status": kind.status,
        "detail": str(error) if kind is not _UNMAPPED else None,
    }
    if isinstance(error, TranscriptFormatError):
        body["errors"] = [
            {"reason": e.reason} if e.line is None else {"line": e.line, "reason": e.reason}
            for e in error.errors
        ]
    return {key: value for key, value in body.items() if value is not None}


async def _handle_domain_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)  # registered for DomainError only
    body = problem_body(error)
    if body["status"] >= status.HTTP_500_INTERNAL_SERVER_ERROR:
        logger.error("Request failed: %s", type(error).__name__, exc_info=error)
    return JSONResponse(body, status_code=body["status"], media_type=PROBLEM_JSON)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _handle_domain_error)
