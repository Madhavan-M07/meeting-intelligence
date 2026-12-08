from uuid import uuid4

import pytest

from app.domain.meeting import Meeting, MeetingStatus, NewMeeting
from app.ingestion.txt_parser import parse_txt
from app.services.processing import MeetingProcessor
from tests.fakes import FakeEmbedder, FakeMeetingRepository, FakeUnitOfWork

pytestmark = pytest.mark.anyio

TRANSCRIPT = parse_txt("[00:00:01] Priya: Ship it Friday.\n[00:00:05] Bob: QA needs two days.\n")


async def stored(uow: FakeUnitOfWork) -> Meeting:
    return await uow.meetings.add(NewMeeting("Beta sync", None, "beta.txt", TRANSCRIPT))


async def test_meeting_is_chunked_embedded_stored_and_ready() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())
    embedder = FakeEmbedder()
    meeting = await stored(uow)

    await MeetingProcessor(lambda: uow, embedder).process(meeting.id)

    [(chunk, vector, model)] = uow.chunks.stored[meeting.id]
    assert (chunk.first_seq, chunk.last_seq) == (0, 1)
    assert len(vector) == embedder.dimension
    assert model == "fake-embedder"
    assert embedder.documents[0].startswith("Meeting: Beta sync | Speakers: Priya, Bob")
    assert uow.meetings.meetings[meeting.id].status is MeetingStatus.READY
    assert uow.commits == 1


async def test_failure_marks_meeting_failed_with_a_short_reason() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())
    meeting = await stored(uow)

    await MeetingProcessor(lambda: uow, FakeEmbedder(fail=True)).process(meeting.id)

    failed = uow.meetings.meetings[meeting.id]
    assert failed.status is MeetingStatus.FAILED
    assert failed.error == "Processing failed (RuntimeError)"
    assert uow.chunks.stored == {}
    assert uow.rollbacks == 1  # the indexing transaction was rolled back


async def test_meeting_deleted_before_processing_is_skipped_quietly() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())

    await MeetingProcessor(lambda: uow, FakeEmbedder()).process(uuid4())

    assert uow.chunks.stored == {}
