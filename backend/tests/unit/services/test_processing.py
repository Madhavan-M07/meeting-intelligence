from uuid import uuid4

import pytest

from app.domain.meeting import Meeting, MeetingStatus, NewMeeting, SummaryStatus
from app.ingestion.txt_parser import parse_txt
from app.services.processing import MeetingProcessor
from tests.fakes import FakeEmbedder, FakeMeetingRepository, FakeSummarizer, FakeUnitOfWork

pytestmark = pytest.mark.anyio

TRANSCRIPT = parse_txt("[00:00:01] Priya: Ship it Friday.\n[00:00:05] Bob: QA needs two days.\n")


async def stored(uow: FakeUnitOfWork) -> Meeting:
    return await uow.meetings.add(NewMeeting("Beta sync", None, "beta.txt", TRANSCRIPT))


def processor(
    uow: FakeUnitOfWork,
    embedder: FakeEmbedder | None = None,
    summarizer: FakeSummarizer | None = None,
) -> MeetingProcessor:
    return MeetingProcessor(lambda: uow, embedder or FakeEmbedder(), summarizer or FakeSummarizer())


async def test_meeting_is_chunked_embedded_stored_and_ready() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())
    embedder = FakeEmbedder()
    meeting = await stored(uow)

    await processor(uow, embedder).process(meeting.id)

    [(chunk, vector, model)] = uow.chunks.stored[meeting.id]
    assert (chunk.first_seq, chunk.last_seq) == (0, 1)
    assert len(vector) == embedder.dimension
    assert model == "fake-embedder"
    assert embedder.documents[0].startswith("Meeting: Beta sync | Speakers: Priya, Bob")
    assert uow.meetings.meetings[meeting.id].status is MeetingStatus.READY


async def test_failure_marks_meeting_failed_with_a_short_reason() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())
    meeting = await stored(uow)

    await processor(uow, FakeEmbedder(fail=True)).process(meeting.id)

    failed = uow.meetings.meetings[meeting.id]
    assert failed.status is MeetingStatus.FAILED
    assert failed.error == "Processing failed (RuntimeError)"
    assert failed.summary_status is SummaryStatus.PENDING  # no summary for a failed meeting
    assert uow.chunks.stored == {}
    assert uow.rollbacks == 1  # the indexing transaction was rolled back


async def test_meeting_deleted_before_processing_is_skipped_quietly() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())

    await processor(uow).process(uuid4())

    assert uow.chunks.stored == {}


async def test_after_indexing_the_summary_is_written_from_the_transcript() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())
    summarizer = FakeSummarizer()
    meeting = await stored(uow)

    await processor(uow, summarizer=summarizer).process(meeting.id)

    done = uow.meetings.meetings[meeting.id]
    assert done.status is MeetingStatus.READY
    assert done.summary == "Ship Friday if QA agrees."
    assert done.topics == ("QA",)
    assert done.summary_status is SummaryStatus.READY
    assert uow.meetings.summary_versions[meeting.id] == "fake_summary_v1"
    assert [u.speaker for u in summarizer.inputs[0]] == ["Priya", "Bob"]
    assert uow.commits == 3  # index, read the transcript, store the summary: none spans the model


async def test_a_failed_summary_keeps_the_meeting_ready_and_can_be_retried() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())
    meeting = await stored(uow)

    await processor(uow, summarizer=FakeSummarizer(fail=True)).process(meeting.id)

    failed = uow.meetings.meetings[meeting.id]
    assert failed.status is MeetingStatus.READY
    assert failed.summary is None
    assert failed.summary_status is SummaryStatus.FAILED

    await processor(uow).summarize(meeting.id)

    assert uow.meetings.meetings[meeting.id].summary_status is SummaryStatus.READY


async def test_an_empty_model_reply_is_a_failed_summary() -> None:
    uow = FakeUnitOfWork(FakeMeetingRepository())
    meeting = await stored(uow)

    await processor(uow, summarizer=FakeSummarizer(empty=True)).process(meeting.id)

    assert uow.meetings.meetings[meeting.id].summary_status is SummaryStatus.FAILED
