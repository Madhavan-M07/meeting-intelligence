from datetime import date
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.meeting_repository import SqlMeetingRepository
from app.db.models import Base, MeetingRow, UtteranceRow
from app.domain.errors import InvalidCursorError
from app.domain.meeting import MeetingStatus, MeetingSummary, NewMeeting, SummaryStatus
from app.domain.outcomes import (
    ActionItemStatus,
    NewActionItem,
    NewDecision,
    OutcomeKind,
    OutcomeSource,
)
from app.ingestion.txt_parser import parse_txt

pytestmark = pytest.mark.anyio

TRANSCRIPT = parse_txt(
    "[00:00:01] Priya: Let's ship the beta on Friday.\n"
    "[00:00:09] Bob: Agreed, but QA needs two more days.\n"
    "[00:00:15] Priya: Then Tuesday.\n"
)


def new_meeting(title: str = "Beta launch sync") -> NewMeeting:
    return NewMeeting(
        title=title,
        meeting_date=date(2026, 11, 30),
        source_filename="beta-launch-sync.txt",
        transcript=TRANSCRIPT,
    )


async def test_migrations_match_orm_models(session: AsyncSession) -> None:
    connection = await session.connection()

    differences = await connection.run_sync(
        lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata)
    )

    assert differences == []


async def test_add_stores_meeting_and_utterances_in_order(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)

    meeting = await repository.add(new_meeting())
    await session.commit()

    assert meeting.title == "Beta launch sync"
    assert meeting.meeting_date == date(2026, 11, 30)
    assert meeting.source_format == "txt"
    assert meeting.status is MeetingStatus.PROCESSING
    assert meeting.duration_s == 15.0
    assert meeting.topics == ()
    assert await repository.get(meeting.id) == meeting

    rows = (
        await session.scalars(
            select(UtteranceRow)
            .where(UtteranceRow.meeting_id == meeting.id)
            .order_by(UtteranceRow.seq)
        )
    ).all()
    assert [(r.seq, r.speaker, r.start_s, r.end_s, r.text) for r in rows] == [
        (u.seq, u.speaker, u.start_s, u.end_s, u.text) for u in TRANSCRIPT.utterances
    ]


async def test_get_unknown_meeting_returns_none(session: AsyncSession) -> None:
    assert await SqlMeetingRepository(session).get(uuid4()) is None


async def test_list_page_walks_all_meetings_newest_first(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    for title in ("first", "second", "third"):
        await repository.add(new_meeting(title))
        await session.commit()  # separate transactions, so created_at differs

    first_page = await repository.list_page(limit=2)
    assert first_page.next_cursor is not None
    last_page = await repository.list_page(limit=2, cursor=first_page.next_cursor)

    assert [m.title for m in first_page.items] == ["third", "second"]
    assert [m.title for m in last_page.items] == ["first"]
    assert last_page.next_cursor is None


async def test_list_page_rejects_a_tampered_cursor(session: AsyncSession) -> None:
    with pytest.raises(InvalidCursorError):
        await SqlMeetingRepository(session).list_page(limit=2, cursor="not-a-cursor")


async def test_set_status_records_failure_reason(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())
    await session.commit()

    await repository.set_status(meeting.id, MeetingStatus.FAILED, error="extraction timed out")
    await session.commit()
    session.expunge_all()  # re-read from the database, not the identity map

    updated = await repository.get(meeting.id)
    assert updated is not None
    assert updated.status is MeetingStatus.FAILED
    assert updated.error == "extraction timed out"
    assert updated.updated_at >= meeting.updated_at


async def test_deleting_a_meeting_deletes_its_utterances(session: AsyncSession) -> None:
    meeting = await SqlMeetingRepository(session).add(new_meeting())
    await session.commit()

    await session.execute(delete(MeetingRow).where(MeetingRow.id == meeting.id))
    await session.commit()

    remaining = await session.scalar(select(func.count()).select_from(UtteranceRow))
    assert remaining == 0


async def test_duplicate_utterance_seq_is_rejected(session: AsyncSession) -> None:
    meeting = await SqlMeetingRepository(session).add(new_meeting())
    await session.commit()

    with pytest.raises(IntegrityError):
        await session.execute(
            insert(UtteranceRow).values(
                meeting_id=meeting.id, seq=0, speaker="Eve", start_s=0.0, text="duplicate"
            )
        )


async def test_meetings_know_their_speakers_in_order_of_first_appearance(
    session: AsyncSession,
) -> None:
    repository = SqlMeetingRepository(session)
    added = await repository.add(new_meeting())
    await session.commit()
    session.expunge_all()

    fetched = await repository.get(added.id)
    page = await repository.list_page(limit=10)

    assert added.speakers == ("Priya", "Bob")
    assert fetched is not None and fetched.speakers == ("Priya", "Bob")
    assert page.items[0].speakers == ("Priya", "Bob")


async def test_list_page_filters_by_title_case_insensitively(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    for title in ("Beta launch sync", "Q1 planning", "100% done review"):
        await repository.add(new_meeting(title))
    await session.commit()

    beta = await repository.list_page(limit=10, title_query="BETA")
    percent = await repository.list_page(limit=10, title_query="100%")
    underscore = await repository.list_page(limit=10, title_query="_")

    assert [m.title for m in beta.items] == ["Beta launch sync"]
    assert [m.title for m in percent.items] == ["100% done review"]
    assert underscore.items == ()  # "_" is matched literally, not as a wildcard


async def test_talk_time_sums_utterance_durations_per_speaker(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())
    await session.commit()

    talk = await repository.talk_time(meeting.id)

    # Priya: 00:01-00:09 (8 s) + last line without end time (0 s); Bob: 00:09-00:15 (6 s)
    assert [(t.name, t.talk_time_s, t.utterance_count) for t in talk] == [
        ("Priya", 8.0, 2),
        ("Bob", 6.0, 1),
    ]


async def test_utterances_page_from_a_line_and_search_text(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())
    await session.commit()

    first = await repository.utterances(meeting.id, from_seq=0, limit=2)
    rest = await repository.utterances(meeting.id, from_seq=2, limit=2)
    found = await repository.utterances(meeting.id, from_seq=0, limit=10, text_query="qa")

    assert [u.seq for u in first.items] == [0, 1]
    assert first.next_from_seq == 2
    assert [(u.seq, u.speaker, u.text) for u in rest.items] == [(2, "Priya", "Then Tuesday.")]
    assert rest.next_from_seq is None
    assert [u.seq for u in found.items] == [1]


async def test_a_new_meeting_has_a_pending_summary(session: AsyncSession) -> None:
    meeting = await SqlMeetingRepository(session).add(new_meeting())

    assert meeting.summary_status is SummaryStatus.PENDING
    assert meeting.summary is None


async def test_a_summary_is_stored_with_its_topics_and_prompt_version(
    session: AsyncSession,
) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())

    await repository.save_summary(
        meeting.id, MeetingSummary("Ship Tuesday.", ("Launch", "QA")), "summary_v1"
    )
    session.expire_all()

    stored = await repository.get(meeting.id)
    assert stored is not None
    assert (stored.summary, stored.topics) == ("Ship Tuesday.", ("Launch", "QA"))
    assert stored.summary_status is SummaryStatus.READY
    version = await session.scalar(
        select(MeetingRow.extraction_version).where(MeetingRow.id == meeting.id)
    )
    assert version == "summary_v1"


async def test_only_pending_summaries_of_ready_meetings_count_as_interrupted(
    session: AsyncSession,
) -> None:
    repository = SqlMeetingRepository(session)
    interrupted = await repository.add(new_meeting("Interrupted"))
    await repository.set_status(interrupted.id, MeetingStatus.READY)
    still_processing = await repository.add(new_meeting("Still processing"))
    done = await repository.add(new_meeting("Done"))
    await repository.set_status(done.id, MeetingStatus.READY)
    await repository.set_summary_status(done.id, SummaryStatus.READY)

    assert await repository.fail_interrupted_summaries() == 1
    session.expire_all()

    statuses = {
        m.title: m.summary_status
        for m in [await repository.get(i.id) for i in (interrupted, still_processing, done)]
        if m is not None
    }
    assert statuses == {
        "Interrupted": SummaryStatus.FAILED,
        "Still processing": SummaryStatus.PENDING,
        "Done": SummaryStatus.READY,
    }


async def test_outcomes_are_stored_and_read_back_with_their_source_lines(
    session: AsyncSession,
) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())
    summary = MeetingSummary(
        "Ship Tuesday.",
        ("Launch",),
        decisions=(NewDecision("Ship on Tuesday", ("Priya", "Bob"), (1, 2), 9.0),),
        action_items=(
            NewActionItem("Finish QA", "Bob", "Tuesday", (1,), 9.0),
            NewActionItem("Book the launch call", None, None, (0,), 1.0),
        ),
    )

    await repository.save_summary(meeting.id, summary, "summary_v2")
    session.expire_all()
    outcomes = await repository.outcomes(meeting.id)

    [decision] = outcomes.decisions
    assert (decision.text, decision.made_by) == ("Ship on Tuesday", ("Priya", "Bob"))
    assert decision.sources == (
        OutcomeSource(1, "Bob", 9.0),
        OutcomeSource(2, "Priya", 15.0),
    )
    # in transcript order, not the order they were extracted in
    assert [(a.task, a.owner, a.due_text) for a in outcomes.action_items] == [
        ("Book the launch call", None, None),
        ("Finish QA", "Bob", "Tuesday"),
    ]
    assert {a.status for a in outcomes.action_items} == {ActionItemStatus.OPEN}
    assert outcomes.open_action_item_count == 2


async def test_writing_outcomes_again_replaces_the_old_ones(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())
    first = MeetingSummary("v1", (), (NewDecision("Old", (), (0,), 1.0),))
    second = MeetingSummary("v2", (), (NewDecision("New", (), (2,), 15.0),))

    await repository.save_summary(meeting.id, first, "summary_v2")
    await repository.save_summary(meeting.id, second, "summary_v2")

    assert [d.text for d in (await repository.outcomes(meeting.id)).decisions] == ["New"]


async def test_the_database_refuses_an_outcome_without_a_source(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())

    with pytest.raises(IntegrityError, match="cites_a_source"):
        await repository.save_summary(
            meeting.id, MeetingSummary("x", (), (NewDecision("Uncited", (), (), 0.0),)), "v"
        )


async def test_a_meeting_without_outcomes_has_empty_lists(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    meeting = await repository.add(new_meeting())

    outcomes = await repository.outcomes(meeting.id)

    assert (outcomes.decisions, outcomes.action_items) == ((), ())


async def test_outcome_lines_are_the_cited_lines_of_ready_meetings(
    session: AsyncSession,
) -> None:
    repository = SqlMeetingRepository(session)
    ready = await repository.add(new_meeting("Ready"))
    await repository.set_status(ready.id, MeetingStatus.READY)
    processing = await repository.add(new_meeting("Processing"))
    summary = MeetingSummary(
        "s",
        (),
        decisions=(NewDecision("Ship Tuesday", ("Priya",), (2, 0), 1.0),),
        action_items=(
            NewActionItem("Finish QA", "Bob", None, (1,), 9.0),
            NewActionItem("Plan launch", "Priya", None, (2,), 15.0),
        ),
    )
    for meeting in (ready, processing):
        await repository.save_summary(meeting.id, summary, "summary_v2")

    [group] = await repository.outcome_lines(OutcomeKind.DECISIONS)
    assert (group.meeting_id, group.meeting_title) == (ready.id, "Ready")
    assert [u.seq for u in group.utterances] == [0, 2]

    [bobs] = await repository.outcome_lines(OutcomeKind.ACTION_ITEMS, person="Bob")
    assert [(u.seq, u.speaker) for u in bobs.utterances] == [(1, "Bob")]

    assert await repository.outcome_lines(OutcomeKind.DECISIONS, person="Bob") == ()
    assert await repository.outcome_lines(OutcomeKind.DECISIONS, [processing.id]) == ()
