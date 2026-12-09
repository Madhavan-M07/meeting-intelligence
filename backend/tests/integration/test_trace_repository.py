"""SqlTraceRepository against real Postgres."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.conversation_repository import SqlConversationRepository
from app.db.models import QueryTraceRow
from app.db.trace_repository import SqlTraceRepository
from app.domain.conversation import Exchange
from app.domain.routing import Route
from app.domain.trace import QueryTrace, RetrievedChunk

pytestmark = pytest.mark.anyio

MEETING = UUID(int=7)
CHUNK = UUID(int=11)


def trace_for(exchange: Exchange) -> QueryTrace:
    return QueryTrace(
        id=uuid4(),
        message_id=exchange.answer_id,
        standalone_question="What did Bob say about QA?",
        route=Route.SPEAKER_SPECIFIC,
        speaker="Bob",
        scope_meeting_ids=(MEETING,),
        retrieved=(RetrievedChunk(CHUNK, MEETING, 0.032),),
        outcome_lines=0,
        context_lines=3,
        answer_model="qwen2.5:3b",
        latency_ms={"route": 200, "retrieve": 40, "generate": 900, "total": 1140},
        answered=True,
        citations=2,
        invalid_citations=1,
    )


async def save(session: AsyncSession) -> tuple[UUID, QueryTrace]:
    cid = uuid4()
    exchange = Exchange(cid, True, (MEETING,), "And Bob?", "Two days [S1].", (), True)
    await SqlConversationRepository(session).save_exchange(exchange)
    trace = trace_for(exchange)
    await SqlTraceRepository(session).add(trace)
    await session.flush()
    return cid, trace


async def test_a_trace_is_stored_next_to_its_answer(session: AsyncSession) -> None:
    _, trace = await save(session)

    row = await session.get(QueryTraceRow, trace.id)

    assert row is not None
    assert row.message_id == trace.message_id  # the saved answer has the id the trace points to
    assert (row.route, row.standalone_q) == ("speaker_specific", "What did Bob say about QA?")
    assert row.filters == {"meeting_ids": [str(MEETING)], "speaker": "Bob"}
    assert row.retrieved == [
        {"rank": 1, "chunk_id": str(CHUNK), "meeting_id": str(MEETING), "rrf_score": 0.032}
    ]
    assert row.models == {"answer": "qwen2.5:3b"}
    assert row.latency_ms == {"route": 200, "retrieve": 40, "generate": 900, "total": 1140}
    assert (row.answered, row.citations, row.invalid_citations) == (True, 2, 1)


async def test_forgetting_a_conversation_removes_its_traces(session: AsyncSession) -> None:
    cid, trace = await save(session)

    await SqlConversationRepository(session).delete(cid)
    await session.flush()
    session.expunge_all()

    remaining = await session.scalar(
        select(func.count()).select_from(QueryTraceRow).where(QueryTraceRow.id == trace.id)
    )
    assert remaining == 0
