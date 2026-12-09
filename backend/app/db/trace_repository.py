"""Postgres storage for query traces. Methods don't commit: the caller owns the transaction."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QueryTraceRow
from app.domain.trace import QueryTrace


class SqlTraceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, trace: QueryTrace) -> None:
        self._session.add(
            QueryTraceRow(
                id=trace.id,
                message_id=trace.message_id,
                standalone_q=trace.standalone_question,
                route=str(trace.route),
                filters={
                    "meeting_ids": [str(m) for m in trace.scope_meeting_ids],
                    "speaker": trace.speaker,
                },
                retrieved=[
                    {
                        "rank": rank,
                        "chunk_id": str(hit.chunk_id),
                        "meeting_id": str(hit.meeting_id),
                        "rrf_score": hit.rrf_score,
                    }
                    for rank, hit in enumerate(trace.retrieved, start=1)
                ],
                outcome_lines=trace.outcome_lines,
                context_lines=trace.context_lines,
                models={"answer": trace.answer_model},
                latency_ms=dict(trace.latency_ms),
                answered=trace.answered,
                citations=trace.citations,
                invalid_citations=trace.invalid_citations,
            )
        )
