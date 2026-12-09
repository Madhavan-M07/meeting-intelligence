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
    ActionItemRow,
    ConversationRow,
    DecisionRow,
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
from app.domain.outcomes import (
    ActionItem,
    ActionItemStatus,
    Decision,
    MeetingLines,
    MeetingOutcomes,
    OutcomeKind,
    OutcomeSource,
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
            items=tuple(_to_utterance(r) for r in page),
            next_from_seq=page[-1].seq + 1 if has_more else None,
        )

    async def all_utterances(self, meeting_id: UUID) -> tuple[Utterance, ...]:
        """Every line of the meeting, in order (for chunking)."""
        rows = await self._session.scalars(
            select(UtteranceRow)
            .where(UtteranceRow.meeting_id == meeting_id)
            .order_by(UtteranceRow.seq)
        )
        return tuple(_to_utterance(r) for r in rows)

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
        return tuple(_to_utterance(r) for r in rows)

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
        """Store the summary, topics, decisions and action items, with the prompt version that
        wrote them. Outcomes from an earlier run are replaced.
        """
        await self._session.execute(delete(DecisionRow).where(DecisionRow.meeting_id == meeting_id))
        await self._session.execute(
            delete(ActionItemRow).where(ActionItemRow.meeting_id == meeting_id)
        )
        if summary.decisions:
            await self._session.execute(
                insert(DecisionRow),
                [
                    {
                        "meeting_id": meeting_id,
                        "text": d.text,
                        "made_by": list(d.made_by),
                        "source_seqs": list(d.source_seqs),
                        "start_s": d.start_s,
                    }
                    for d in summary.decisions
                ],
            )
        if summary.action_items:
            await self._session.execute(
                insert(ActionItemRow),
                [
                    {
                        "meeting_id": meeting_id,
                        "task": a.task,
                        "owner": a.owner,
                        "due_text": a.due_text,
                        "source_seqs": list(a.source_seqs),
                        "start_s": a.start_s,
                    }
                    for a in summary.action_items
                ],
            )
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

    async def outcomes(self, meeting_id: UUID) -> MeetingOutcomes:
        """The meeting's decisions and action items in transcript order, each with its source
        lines (speaker and time).
        """
        decisions = (
            await self._session.scalars(
                select(DecisionRow)
                .where(DecisionRow.meeting_id == meeting_id)
                .order_by(DecisionRow.start_s, DecisionRow.created_at)
            )
        ).all()
        action_items = (
            await self._session.scalars(
                select(ActionItemRow)
                .where(ActionItemRow.meeting_id == meeting_id)
                .order_by(ActionItemRow.start_s, ActionItemRow.created_at)
            )
        ).all()
        cited = [row.source_seqs for row in decisions] + [row.source_seqs for row in action_items]
        seqs = {seq for row_seqs in cited for seq in row_seqs}
        lines = await self._lines_by_seq(meeting_id, seqs)
        return MeetingOutcomes(
            decisions=tuple(
                Decision(
                    id=row.id,
                    text=row.text,
                    made_by=tuple(row.made_by),
                    sources=_sources(row.source_seqs, lines),
                )
                for row in decisions
            ),
            action_items=tuple(
                ActionItem(
                    id=row.id,
                    task=row.task,
                    owner=row.owner,
                    due_text=row.due_text,
                    status=ActionItemStatus(row.status),
                    sources=_sources(row.source_seqs, lines),
                )
                for row in action_items
            ),
        )

    async def outcome_lines(
        self, kind: OutcomeKind, meeting_ids: Sequence[UUID] = (), person: str | None = None
    ) -> tuple[MeetingLines, ...]:
        """The transcript lines that the stored decisions or action items cite, of `ready`
        meetings (all of them, or only `meeting_ids`). With `person`, only their outcomes: the
        owner of an action item, or one of the people who made a decision. Oldest meeting first,
        lines in transcript order.
        """
        cited = await self._cited_seqs(kind, meeting_ids, person)
        groups: list[MeetingLines] = []
        for (meeting_id, title), seqs in cited.items():
            rows = await self._session.scalars(
                select(UtteranceRow)
                .where(UtteranceRow.meeting_id == meeting_id, UtteranceRow.seq.in_(seqs))
                .order_by(UtteranceRow.seq)
            )
            groups.append(MeetingLines(meeting_id, title, tuple(_to_utterance(r) for r in rows)))
        return tuple(groups)

    async def _cited_seqs(
        self, kind: OutcomeKind, meeting_ids: Sequence[UUID], person: str | None
    ) -> dict[tuple[UUID, str], set[int]]:
        if kind is OutcomeKind.DECISIONS:
            meeting_id_column, seqs_column = DecisionRow.meeting_id, DecisionRow.source_seqs
            matches_person = DecisionRow.made_by.contains([person])
        else:
            meeting_id_column, seqs_column = ActionItemRow.meeting_id, ActionItemRow.source_seqs
            matches_person = ActionItemRow.owner == person
        query = (
            select(meeting_id_column, seqs_column, MeetingRow.title)
            .join(MeetingRow, MeetingRow.id == meeting_id_column)
            .where(MeetingRow.status == MeetingStatus.READY.value)
            .order_by(MeetingRow.meeting_date.asc().nulls_last(), MeetingRow.created_at)
        )
        if meeting_ids:
            query = query.where(meeting_id_column.in_(meeting_ids))
        if person is not None:
            query = query.where(matches_person)
        cited: dict[tuple[UUID, str], set[int]] = {}
        for meeting_id, seqs, title in await self._session.execute(query):
            cited.setdefault((meeting_id, title), set()).update(seqs)
        return cited

    async def _lines_by_seq(self, meeting_id: UUID, seqs: set[int]) -> dict[int, OutcomeSource]:
        if not seqs:
            return {}
        rows = await self._session.execute(
            select(UtteranceRow.seq, UtteranceRow.speaker, UtteranceRow.start_s).where(
                UtteranceRow.meeting_id == meeting_id, UtteranceRow.seq.in_(seqs)
            )
        )
        return {seq: OutcomeSource(seq, speaker, start_s) for seq, speaker, start_s in rows}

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


def _sources(seqs: Sequence[int], lines: dict[int, OutcomeSource]) -> tuple[OutcomeSource, ...]:
    return tuple(lines[seq] for seq in seqs if seq in lines)


def _to_utterance(row: UtteranceRow) -> Utterance:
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
