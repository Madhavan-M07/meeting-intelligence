import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.errors import PROBLEM_JSON
from app.config import Settings
from app.domain.errors import (
    DependencyUnavailableError,
    DomainError,
    InvalidCursorError,
    LineError,
    TranscriptFormatError,
    UnsupportedFileTypeError,
    UploadTooLargeError,
)
from app.main import create_app


def client_raising(error: Exception) -> TestClient:
    """An app with one extra route that raises `error`."""
    app: FastAPI = create_app(Settings(app_env="test"))

    @app.get("/boom")
    async def boom() -> None:
        raise error

    return TestClient(app, raise_server_exceptions=False)


def test_transcript_format_error_lists_every_problem_with_line_numbers() -> None:
    error = TranscriptFormatError(
        [LineError(None, "no utterances found"), LineError(14, "timestamp goes backwards")]
    )

    response = client_raising(error).get("/boom")

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_JSON
    assert response.json() == {
        "type": "https://meeting-intelligence/errors/transcript-format",
        "title": "Transcript format is invalid",
        "status": 422,
        "detail": "Transcript format is invalid: 2 problem(s) found",
        "errors": [
            {"reason": "no utterances found"},
            {"line": 14, "reason": "timestamp goes backwards"},
        ],
    }


@pytest.mark.parametrize(
    ("error", "status", "slug"),
    [
        (UnsupportedFileTypeError("notes.pdf", [".txt", ".vtt"]), 415, "unsupported-file-type"),
        (UploadTooLargeError(5 * 1024 * 1024), 413, "upload-too-large"),
        (InvalidCursorError("invalid pagination cursor"), 400, "invalid-cursor"),
        (DependencyUnavailableError("db"), 503, "dependency-unavailable"),
    ],
)
def test_each_domain_error_gets_its_status(error: DomainError, status: int, slug: str) -> None:
    response = client_raising(error).get("/boom")

    assert response.status_code == status
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["status"] == status
    assert body["type"] == f"https://meeting-intelligence/errors/{slug}"
    assert body["detail"] == str(error)


def test_upload_too_large_message_is_readable() -> None:
    assert str(UploadTooLargeError(5 * 1024 * 1024)) == "File is larger than the 5 MB limit"


def test_unmapped_domain_error_is_500_without_leaking_details() -> None:
    class SomethingNewError(DomainError):
        pass

    response = client_raising(SomethingNewError("internal secret")).get("/boom")

    assert response.status_code == 500
    assert "internal secret" not in response.text
