"""Postgres storage for chunks and their embeddings, and the two searches over them (ADR 0004):
by meaning (pgvector cosine distance) and by keywords (full-text `tsvector`).
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Row, Select, Text, cast, delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ChunkRow, MeetingRow
from app.domain.chunk import Chunk, ChunkHit, SearchFilters


class SqlChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def replace_for_meeting(
        self,
        meeting_id: UUID,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float]],
        embedding_model: str,
    ) -> None:
        """Store a meeting's chunks with their vectors, removing any it had before.

        Replacing makes re-processing a meeting safe: it never leaves duplicates behind.
        """
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")

        await self._session.execute(delete(ChunkRow).where(ChunkRow.meeting_id == meeting_id))
        if not chunks:
            return
        await self._session.execute(
            insert(ChunkRow),
            [
                {
                    "meeting_id": meeting_id,
                    "first_seq": chunk.first_seq,
                    "last_seq": chunk.last_seq,
                    "speakers": list(chunk.speakers),
                    "start_s": chunk.start_s,
                    "end_s": chunk.end_s,
                    "text": chunk.text,
                    "embedding": list(vector),
                    "embedding_model": embedding_model,
                }
                for chunk, vector in zip(chunks, vectors, strict=True)
            ],
        )

    async def nearest(
        self, vector: Sequence[float], filters: SearchFilters, limit: int
    ) -> list[ChunkHit]:
        """Chunks closest in meaning to `vector`, best first. Score: cosine similarity (-1..1)."""
        distance = ChunkRow.embedding.cosine_distance(list(vector))
        query = _hits(1 - distance, filters).order_by(distance, ChunkRow.id).limit(limit)
        return [_to_hit(row) for row in await self._session.execute(query)]

    async def keyword_matches(
        self, question: str, filters: SearchFilters, limit: int
    ) -> list[ChunkHit]:
        """Chunks sharing words with `question`, best first. Score: `ts_rank_cd`.

        Any word may match (OR), not all of them: a question like "what did Bob say about QA"
        has words ("say") the answer does not need to contain.
        """
        keywords = _any_word_query(question)
        rank = func.ts_rank_cd(ChunkRow.tsv, keywords)
        query = (
            _hits(rank, filters)
            .where(ChunkRow.tsv.bool_op("@@")(keywords))
            .order_by(rank.desc(), ChunkRow.id)
            .limit(limit)
        )
        return [_to_hit(row) for row in await self._session.execute(query)]


def _any_word_query(question: str) -> ColumnElement[Any]:
    """`plainto_tsquery` stems the words and drops stop-words but joins them with AND (`&`);
    switching to OR (`|`) and re-reading with the `simple` config keeps the stemmed words as-is.
    """
    all_words = cast(func.plainto_tsquery("english", question), Text)
    return func.to_tsquery("simple", func.replace(all_words, "&", "|"))


def _hits(score: ColumnElement[Any], filters: SearchFilters) -> Select[*tuple[Any, ...]]:
    """Chunk columns plus their meeting's title and date; the embedding itself is not loaded."""
    query: Select[*tuple[Any, ...]] = select(
        ChunkRow.id,
        ChunkRow.meeting_id,
        MeetingRow.title,
        MeetingRow.meeting_date,
        ChunkRow.first_seq,
        ChunkRow.last_seq,
        ChunkRow.speakers,
        ChunkRow.start_s,
        ChunkRow.end_s,
        ChunkRow.text,
        score.label("score"),
    ).join(MeetingRow, MeetingRow.id == ChunkRow.meeting_id)
    if filters.meeting_ids:
        query = query.where(ChunkRow.meeting_id.in_(filters.meeting_ids))
    if filters.speakers:
        query = query.where(ChunkRow.speakers.overlap(list(filters.speakers)))
    return query


def _to_hit(row: Row[Any]) -> ChunkHit:
    return ChunkHit(
        chunk_id=row.id,
        meeting_id=row.meeting_id,
        meeting_title=row.title,
        meeting_date=row.meeting_date,
        first_seq=row.first_seq,
        last_seq=row.last_seq,
        speakers=tuple(row.speakers),
        start_s=row.start_s,
        end_s=row.end_s,
        text=row.text,
        score=float(row.score),
    )
