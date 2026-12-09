"""SqlConversationRepository against real Postgres."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.conversation_repository import SqlConversationRepository
from app.db.meeting_repository import SqlMeetingRepository
from app.domain.answer import Citation
from app.domain.chat import Role
from app.domain.conversation import Exchange
from app.domain.errors import InvalidCursorError
from app.domain.meeting import NewMeeting
from app.ingestion.txt_parser import parse_txt

pytestmark = pytest.mark.anyio

MEETING = UUID(int=7)
TRANSCRIPT = parse_txt("[00:00:01] Priya: Ship it Friday.\n")
CITATION = Citation("S1", MEETING, "Beta sync", 4, "Bob", 65.5, "QA needs two more days.")


def exchange(cid: UUID, new: bool, question: str = "Who raised QA?") -> Exchange:
    return Exchange(cid, new, (MEETING,), question, "Bob did [S1].", (CITATION,), True)


async def test_saves_and_reads_back_a_conversation_in_order(session: AsyncSession) -> None:
    repo = SqlConversationRepository(session)
    cid = uuid4()

    await repo.save_exchange(exchange(cid, new=True))
    await repo.save_exchange(exchange(cid, new=False, question="And who agreed?"))
    detail = await repo.detail(cid)

    assert detail is not None
    assert detail.conversation.title == "Who raised QA?"
    assert detail.conversation.scope_meeting_ids == (MEETING,)
    assert detail.conversation.message_count == 4
    assert [(m.role, m.text) for m in detail.messages] == [
        (Role.USER, "Who raised QA?"),
        (Role.ASSISTANT, "Bob did [S1]."),
        (Role.USER, "And who agreed?"),
        (Role.ASSISTANT, "Bob did [S1]."),
    ]
    assert detail.messages[1].citations == (CITATION,)  # survives the JSONB round trip
    assert detail.messages[1].answered is True
    assert detail.messages[0].answered is None


async def test_recent_messages_are_the_last_ones_oldest_first(session: AsyncSession) -> None:
    repo = SqlConversationRepository(session)
    cid = uuid4()
    await repo.save_exchange(exchange(cid, new=True, question="First?"))
    await repo.save_exchange(exchange(cid, new=False, question="Second?"))

    recent = await repo.recent_messages(cid, limit=2)

    assert [m.text for m in recent] == ["Second?", "Bob did [S1]."]


async def test_lists_most_recently_active_first_with_cursor_and_search(
    session: AsyncSession,
) -> None:
    repo = SqlConversationRepository(session)
    older, newer = uuid4(), uuid4()
    await repo.save_exchange(exchange(older, new=True, question="Pricing plans?"))
    await session.commit()  # separate transactions, so now() differs
    await repo.save_exchange(exchange(newer, new=True, question="Launch date?"))
    await session.commit()
    await repo.save_exchange(exchange(older, new=False))  # activity moves it to the top
    await session.commit()

    first = await repo.list_page(limit=1)
    second = await repo.list_page(limit=1, cursor=first.next_cursor)
    found = await repo.list_page(limit=10, title_query="launch")

    assert [c.id for c in first.items] == [older]
    assert [c.id for c in second.items] == [newer]
    assert second.next_cursor is None
    assert [c.title for c in found.items] == ["Launch date?"]
    with pytest.raises(InvalidCursorError):
        await repo.list_page(limit=1, cursor="garbage")


async def test_delete_removes_the_conversation_and_its_messages(session: AsyncSession) -> None:
    repo = SqlConversationRepository(session)
    cid = uuid4()
    await repo.save_exchange(exchange(cid, new=True))

    assert await repo.delete(cid) is True
    assert await repo.detail(cid) is None
    assert await repo.recent_messages(cid, limit=10) == ()
    assert await repo.delete(cid) is False


async def test_deleting_chats_about_a_meeting_keeps_chats_across_meetings(
    session: AsyncSession,
) -> None:
    meetings = SqlMeetingRepository(session)
    beta = await meetings.add(NewMeeting("Beta sync", None, "beta.txt", TRANSCRIPT))
    other = await meetings.add(NewMeeting("Q1 planning", None, "q1.txt", TRANSCRIPT))
    repo = SqlConversationRepository(session)
    only_beta, beta_and_other, across_all = uuid4(), uuid4(), uuid4()
    for cid, scope in [
        (only_beta, (beta.id,)),
        (beta_and_other, (beta.id, other.id)),
        (across_all, ()),
    ]:
        await repo.save_exchange(Exchange(cid, True, scope, "When?", "Friday.", (), True))

    assert await repo.delete_about_meeting(beta.id) == 1

    assert await repo.get(only_beta) is None
    assert await repo.get(beta_and_other) is not None
    assert await repo.get(across_all) is not None


async def test_chats_about_a_meeting_are_listed_and_counted_per_meeting(
    session: AsyncSession,
) -> None:
    meetings = SqlMeetingRepository(session)
    beta = await meetings.add(NewMeeting("Beta sync", None, "beta.txt", TRANSCRIPT))
    other = await meetings.add(NewMeeting("Q1 planning", None, "q1.txt", TRANSCRIPT))
    repo = SqlConversationRepository(session)
    about_beta = [uuid4(), uuid4()]
    for cid in about_beta:
        await repo.save_exchange(Exchange(cid, True, (beta.id,), "When?", "Friday.", (), True))
    across_all = uuid4()  # Ask AI: no scope, so not about one meeting
    await repo.save_exchange(Exchange(across_all, True, (), "When?", "Friday.", (), True))

    page = await repo.list_page(limit=10, meeting_id=beta.id)

    assert {c.id for c in page.items} == set(about_beta)
    assert (await repo.list_page(limit=10, meeting_id=other.id)).items == ()
    counts = {m.title: m.conversation_count for m in (await meetings.list_page(10)).items}
    assert counts == {"Beta sync": 2, "Q1 planning": 0}
