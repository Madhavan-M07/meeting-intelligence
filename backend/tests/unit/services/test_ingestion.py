from datetime import date

import pytest

from app.domain.errors import TranscriptFormatError, UnsupportedFileTypeError, UploadTooLargeError
from app.domain.meeting import MeetingStatus
from app.services.ingestion import IngestionService
from tests.fakes import FakeMeetingRepository

pytestmark = pytest.mark.anyio

MAX_BYTES = 1024
VALID = b"[00:00:01] Priya: Let's ship on Friday.\n[00:00:09] Bob: QA needs two more days.\n"


def service(repository: FakeMeetingRepository) -> IngestionService:
    return IngestionService(repository, max_upload_bytes=MAX_BYTES)


async def test_upload_stores_parsed_meeting_as_processing() -> None:
    repository = FakeMeetingRepository()

    uploaded = await service(repository).upload(
        VALID, "beta-sync.txt", title="Beta sync", meeting_date=date(2026, 11, 30)
    )

    assert uploaded.meeting.title == "Beta sync"
    assert uploaded.meeting.meeting_date == date(2026, 11, 30)
    assert uploaded.meeting.source_filename == "beta-sync.txt"
    assert uploaded.meeting.status is MeetingStatus.PROCESSING
    assert uploaded.utterance_count == 2
    assert uploaded.speakers == ["Priya", "Bob"]
    assert [u.speaker for u in repository.added[0].transcript.utterances] == ["Priya", "Bob"]


@pytest.mark.parametrize("title", [None, "", "   "])
async def test_title_defaults_to_file_name(title: str | None) -> None:
    uploaded = await service(FakeMeetingRepository()).upload(
        VALID, "2026-11-30-beta-launch-sync.txt", title=title
    )

    assert uploaded.meeting.title == "2026-11-30-beta-launch-sync"


async def test_title_is_trimmed() -> None:
    uploaded = await service(FakeMeetingRepository()).upload(VALID, "a.txt", title="  Q1 plan ")

    assert uploaded.meeting.title == "Q1 plan"


async def test_file_over_the_limit_is_rejected_and_nothing_stored() -> None:
    repository = FakeMeetingRepository()

    with pytest.raises(UploadTooLargeError):
        await service(repository).upload(b"x" * (MAX_BYTES + 1), "big.txt")

    assert repository.added == []


async def test_broken_transcript_is_rejected_and_nothing_stored() -> None:
    repository = FakeMeetingRepository()

    with pytest.raises(TranscriptFormatError):
        await service(repository).upload(b"no timestamps here", "broken.txt")

    assert repository.added == []


async def test_unsupported_file_type_is_rejected_and_nothing_stored() -> None:
    repository = FakeMeetingRepository()

    with pytest.raises(UnsupportedFileTypeError):
        await service(repository).upload(VALID, "notes.pdf")

    assert repository.added == []
