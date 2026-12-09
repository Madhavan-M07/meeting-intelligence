"""Postgres storage for meetings and their utterances. Returns domain objects, never ORM rows.

Methods don't commit: the caller owns the transaction (see `get_session` in app/api/deps.py).
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import cast
from uuid import UUID

from sqlalchemy import delete, func, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ConversationRow,
    MeetingRow,
    UtteranceRow,
)
from app.db.query_helpers import decode_cursor, encode_cursor, escape_like
from app.domain.meeting import (
    Meeting,
    MeetingPage,
    MeetingStatus,
    MeetingSummary,
    NewMeeting,
    SpeakerTalkTime,
    SummaryStatus,
)
from app.domain.transcript import SourceFormat, Utterance, UtterancePage


class SqlMeetingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, new: NewMeeting) -> Meeting:
        """Store a meeting (status `processing`) together with all its utterances."""
        transcript = new.transcript
        row = MeetingRow(
            title=new.title,
            meeting_date=new.meeting_date,
            source_filename=new.source_filename,
            source_format=transcript.source_format,
            duration_s=transcript.duration_s,
        )
        self._session.add(row)
        await self._session.flush()  # assigns id and server defaults
        await self._session.refresh(row)

        await self._session.execute(
            insert(UtteranceRow),
            [
                {
                    "meeting_id": row.id,
                    "seq": u.seq,
                    "speaker": u.speaker,
                    "start_s": u.start_s,
                    "end_s": u.end_s,
                    "text": u.text,
                }
                for u in transcript.utterances
            ],
        )
        return _to_meeting(row, tuple(transcript.speakers))

    async def get(self, meeting_id: UUID) -> Meeting | None:
        row = await self._session.get(MeetingRow, meeting_id)
        if row is None:
            return None
        speakers = await self._speakers_by_meeting([row.id])
        return _to_meeting(row, speakers.get(row.id, ()))

    async def list_page(
        self, limit: int, cursor: str | None = None, title_query: str | None = None
    ) -> MeetingPage:
        """Newest first. Pass the returned `next_cursor` to get the following page.

        `title_query` keeps meetings whose title contains it (case-insensitive).
        """
        query = select(MeetingRow).order_by(MeetingRow.created_at.desc(), MeetingRow.id.desc())
        if title_query:
            query = query.where(
                MeetingRow.title.ilike(f"%{escape_like(title_query)}%", escape="\\")
            )
        if cursor is not None:
            created_at, meeting_id = decode_cursor(cursor)
            query = query.where(
                tuple_(MeetingRow.created_at, MeetingRow.id) < tuple_(created_at, meeting_id)
            )
        rows = (await self._session.scalars(query.limit(limit + 1))).all()

        page, has_more = rows[:limit], len(rows) > limit
        next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if has_more else None
        ids = [r.id for r in page]
        speakers = await self._speakers_by_meeting(ids)
        chats = await self._conversation_counts(ids)
        return MeetingPage(
            items=tuple(
                replace(
                    _to_meeting(r, speakers.get(r.id, ())), conversation_count=chats.get(r.id, 0)
                )
                for r in page
            ),
            next_cursor=next_cursor,
        )

    async def utterances(
        self, meeting_id: UUID, from_seq: int, limit: int, text_query: str | None = None
    ) -> UtterancePage:
        """Lines with seq >= from_seq, in order. `text_query` keeps lines containing it."""
        query = (
            select(UtteranceRow)
            .where(UtteranceRow.meeting_id == meeting_id, UtteranceRow.seq >= from_seq)
            .order_by(UtteranceRow.seq)
            .limit(limit + 1)
        )
        if text_query:
            query = query.where(
                UtteranceRow.text.ilike(f"%{escape_like(text_query)}%", escape="\\")
            )
        rows = (await self._session.scalars(query)).all()

        page, has_more = rows[:limit], len(rows) > limit
        return UtterancePage(
            items=tuple(to_utterance(r) for r in page),
            next_from_seq=page[-1].seq + 1 if has_more else None,
        )

    async def all_utterances(self, meeting_id: UUID) -> tuple[Utterance, ...]:
        """Every line of the meeting, in order (for chunking)."""
        rows = await self._session.scalars(
            select(UtteranceRow)
            .where(UtteranceRow.meeting_id == meeting_id)
            .order_by(UtteranceRow.seq)
        )
        return tuple(to_utterance(r) for r in rows)

    async def utterances_between(
        self, meeting_id: UUID, first_seq: int, last_seq: int
    ) -> tuple[Utterance, ...]:
        """Lines first_seq..last_seq (inclusive), in order: the lines of one chunk."""
        rows = await self._session.scalars(
            select(UtteranceRow)
            .where(
                UtteranceRow.meeting_id == meeting_id,
                UtteranceRow.seq.between(first_seq, last_seq),
            )
            .order_by(UtteranceRow.seq)
        )
        return tuple(to_utterance(r) for r in rows)

    async def speaker_names(self, meeting_ids: Sequence[UUID] = ()) -> tuple[str, ...]:
        """Distinct speakers of the `ready` meetings (all of them, or only `meeting_ids`), A-Z."""
        query = (
            select(UtteranceRow.speaker)
            .join(MeetingRow, MeetingRow.id == UtteranceRow.meeting_id)
            .where(MeetingRow.status == MeetingStatus.READY.value)
            .distinct()
            .order_by(UtteranceRow.speaker)
        )
        if meeting_ids:
            query = query.where(UtteranceRow.meeting_id.in_(meeting_ids))
        return tuple(await self._session.scalars(query))

    async def talk_time(self, meeting_id: UUID) -> tuple[SpeakerTalkTime, ...]:
        """Per speaker: total speaking time and number of utterances, in order of first appearance.

        An utterance without an end time (the last line of a .txt file) counts as zero seconds.
        """
        duration = func.coalesce(UtteranceRow.end_s, UtteranceRow.start_s) - UtteranceRow.start_s
        rows = await self._session.execute(
            select(UtteranceRow.speaker, func.sum(duration), func.count())
            .where(UtteranceRow.meeting_id == meeting_id)
            .group_by(UtteranceRow.speaker)
            .order_by(func.min(UtteranceRow.seq))
        )
        return tuple(
            SpeakerTalkTime(name=speaker, talk_time_s=round(float(total), 1), utterance_count=count)
            for speaker, total, count in rows
        )

    async def set_status(
        self, meeting_id: UUID, status: MeetingStatus, error: str | None = None
    ) -> None:
        await self._session.execute(
            update(MeetingRow)
            .where(MeetingRow.id == meeting_id)
            .values(status=status.value, error=error, updated_at=func.now())
        )

    async def set_summary_status(self, meeting_id: UUID, status: SummaryStatus) -> None:
        await self._session.execute(
            update(MeetingRow)
            .where(MeetingRow.id == meeting_id)
            .values(summary_status=status.value, updated_at=func.now())
        )

    async def save_summary(self, meeting_id: UUID, summary: MeetingSummary, version: str) -> None:
        """Store the summary and topics, with the prompt version that wrote them. Its decisions and
        action items are stored by the outcome repository, in the same transaction.
        """
        await self._session.execute(
            update(MeetingRow)
            .where(MeetingRow.id == meeting_id)
            .values(
                summary=summary.text,
                topics=list(summary.topics),
                extraction_version=version,
                summary_status=SummaryStatus.READY.value,
                updated_at=func.now(),
            )
        )

    async def fail_interrupted_summaries(self) -> int:
        """At startup: summaries still `pending` on a ready meeting were being written by a
        process that has stopped. Mark them failed so they can be retried. Returns how many.
        """
        result = await self._session.execute(
            update(MeetingRow)
            .where(
                MeetingRow.status == MeetingStatus.READY.value,
                MeetingRow.summary_status == SummaryStatus.PENDING.value,
            )
            .values(summary_status=SummaryStatus.FAILED.value, updated_at=func.now())
            .returning(MeetingRow.id)
        )
        return len(result.all())

    async def delete(self, meeting_id: UUID) -> bool:
        """Delete a meeting. Its lines, chunks, decisions and action items go with it (ON DELETE
        CASCADE). False if it did not exist.
        """
        result = await self._session.execute(
            delete(MeetingRow).where(MeetingRow.id == meeting_id).returning(MeetingRow.id)
        )
        return result.first() is not None

    async def _conversation_counts(self, meeting_ids: list[UUID]) -> dict[UUID, int]:
        """Saved conversations whose scope includes each meeting. One query for all meetings."""
        if not meeting_ids:
            return {}
        scoped = select(
            func.unnest(ConversationRow.scope_meeting_ids).label("meeting_id")
        ).subquery()
        rows = await self._session.execute(
            select(scoped.c.meeting_id, func.count())
            .where(scoped.c.meeting_id.in_(meeting_ids))
            .group_by(scoped.c.meeting_id)
        )
        return {meeting_id: count for meeting_id, count in rows}

    async def _speakers_by_meeting(self, meeting_ids: list[UUID]) -> dict[UUID, tuple[str, ...]]:
        """Speaker names per meeting, in order of first appearance. One query for all meetings."""
        if not meeting_ids:
            return {}
        first_seq = func.min(UtteranceRow.seq)
        rows = await self._session.execute(
            select(UtteranceRow.meeting_id, UtteranceRow.speaker)
            .where(UtteranceRow.meeting_id.in_(meeting_ids))
            .group_by(UtteranceRow.meeting_id, UtteranceRow.speaker)
            .order_by(UtteranceRow.meeting_id, first_seq)
        )
        speakers: dict[UUID, list[str]] = {}
        for meeting_id, speaker in rows:
            speakers.setdefault(meeting_id, []).append(speaker)
        return {meeting_id: tuple(names) for meeting_id, names in speakers.items()}


def to_utterance(row: UtteranceRow) -> Utterance:
    return Utterance(
        seq=row.seq, speaker=row.speaker, start_s=row.start_s, end_s=row.end_s, text=row.text
    )


def _to_meeting(row: MeetingRow, speakers: tuple[str, ...]) -> Meeting:
    return Meeting(
        id=row.id,
        title=row.title,
        meeting_date=row.meeting_date,
        source_filename=row.source_filename,
        source_format=cast(SourceFormat, row.source_format),
        status=MeetingStatus(row.status),
        error=row.error,
        duration_s=row.duration_s,
        speakers=speakers,
        summary=row.summary,
        topics=tuple(row.topics),
        summary_status=SummaryStatus(row.summary_status),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
