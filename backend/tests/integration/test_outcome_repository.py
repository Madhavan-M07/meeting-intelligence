"""SqlOutcomeRepository against real Postgres."""

from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.meeting_repository import SqlMeetingRepository
from app.db.outcome_repository import SqlOutcomeRepository
from app.domain.meeting import Meeting, MeetingStatus, NewMeeting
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


async def add_meeting(session: AsyncSession, title: str = "Beta launch sync") -> Meeting:
    return await SqlMeetingRepository(session).add(
        NewMeeting(title, date(2026, 11, 30), "beta-launch-sync.txt", TRANSCRIPT)
    )


async def test_outcomes_are_stored_and_read_back_with_their_source_lines(
    session: AsyncSession,
) -> None:
    outcomes = SqlOutcomeRepository(session)
    meeting = await add_meeting(session)

    await outcomes.replace_for_meeting(
        meeting.id,
        (NewDecision("Ship on Tuesday", ("Priya", "Bob"), (1, 2), 9.0),),
        (
            NewActionItem("Finish QA", "Bob", "Tuesday", (1,), 9.0),
            NewActionItem("Book the launch call", None, None, (0,), 1.0),
        ),
    )
    session.expire_all()
    stored = await outcomes.for_meeting(meeting.id)

    [decision] = stored.decisions
    assert (decision.text, decision.made_by) == ("Ship on Tuesday", ("Priya", "Bob"))
    assert decision.sources == (
        OutcomeSource(1, "Bob", 9.0),
        OutcomeSource(2, "Priya", 15.0),
    )
    # in transcript order, not the order they were extracted in
    assert [(a.task, a.owner, a.due_text) for a in stored.action_items] == [
        ("Book the launch call", None, None),
        ("Finish QA", "Bob", "Tuesday"),
    ]
    assert {a.status for a in stored.action_items} == {ActionItemStatus.OPEN}
    assert stored.open_action_item_count == 2


async def test_writing_outcomes_again_replaces_the_old_ones(session: AsyncSession) -> None:
    outcomes = SqlOutcomeRepository(session)
    meeting = await add_meeting(session)

    await outcomes.replace_for_meeting(meeting.id, (NewDecision("Old", (), (0,), 1.0),), ())
    await outcomes.replace_for_meeting(meeting.id, (NewDecision("New", (), (2,), 15.0),), ())

    assert [d.text for d in (await outcomes.for_meeting(meeting.id)).decisions] == ["New"]


async def test_the_database_refuses_an_outcome_without_a_source(session: AsyncSession) -> None:
    outcomes = SqlOutcomeRepository(session)
    meeting = await add_meeting(session)

    with pytest.raises(IntegrityError, match="cites_a_source"):
        await outcomes.replace_for_meeting(meeting.id, (NewDecision("Uncited", (), (), 0.0),), ())


async def test_a_meeting_without_outcomes_has_empty_lists(session: AsyncSession) -> None:
    meeting = await add_meeting(session)

    stored = await SqlOutcomeRepository(session).for_meeting(meeting.id)

    assert (stored.decisions, stored.action_items) == ((), ())


async def test_cited_lines_are_the_source_lines_of_ready_meetings(session: AsyncSession) -> None:
    outcomes = SqlOutcomeRepository(session)
    ready = await add_meeting(session, "Ready")
    await SqlMeetingRepository(session).set_status(ready.id, MeetingStatus.READY)
    processing = await add_meeting(session, "Processing")
    for meeting in (ready, processing):
        await outcomes.replace_for_meeting(
            meeting.id,
            (NewDecision("Ship Tuesday", ("Priya",), (2, 0), 1.0),),
            (
                NewActionItem("Finish QA", "Bob", None, (1,), 9.0),
                NewActionItem("Plan launch", "Priya", None, (2,), 15.0),
            ),
        )

    [group] = await outcomes.cited_lines(OutcomeKind.DECISIONS)
    assert (group.meeting_id, group.meeting_title) == (ready.id, "Ready")
    assert [u.seq for u in group.utterances] == [0, 2]

    [bobs] = await outcomes.cited_lines(OutcomeKind.ACTION_ITEMS, person="Bob")
    assert [(u.seq, u.speaker) for u in bobs.utterances] == [(1, "Bob")]

    assert await outcomes.cited_lines(OutcomeKind.DECISIONS, person="Bob") == ()
    assert await outcomes.cited_lines(OutcomeKind.DECISIONS, [processing.id]) == ()
