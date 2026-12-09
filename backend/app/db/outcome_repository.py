"""Postgres storage for meeting outcomes: decisions and action items, each citing its source lines
(ADR 0006). Returns domain objects, never ORM rows.

Methods don't commit: the caller owns the transaction.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.meeting_repository import to_utterance
from app.db.models import ActionItemRow, DecisionRow, MeetingRow, UtteranceRow
from app.domain.meeting import MeetingStatus
from app.domain.outcomes import (
    ActionItem,
    ActionItemStatus,
    Decision,
    MeetingLines,
    MeetingOutcomes,
    NewActionItem,
    NewDecision,
    OutcomeKind,
    OutcomeSource,
)


class SqlOutcomeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def replace_for_meeting(
        self,
        meeting_id: UUID,
        decisions: Sequence[NewDecision],
        action_items: Sequence[NewActionItem],
    ) -> None:
        """Store the meeting's outcomes; those from an earlier extraction are removed."""
        await self._session.execute(delete(DecisionRow).where(DecisionRow.meeting_id == meeting_id))
        await self._session.execute(
            delete(ActionItemRow).where(ActionItemRow.meeting_id == meeting_id)
        )
        if decisions:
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
                    for d in decisions
                ],
            )
        if action_items:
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
                    for a in action_items
                ],
            )

    async def for_meeting(self, meeting_id: UUID) -> MeetingOutcomes:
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

    async def cited_lines(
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
            groups.append(MeetingLines(meeting_id, title, tuple(to_utterance(r) for r in rows)))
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


def _sources(seqs: Sequence[int], lines: dict[int, OutcomeSource]) -> tuple[OutcomeSource, ...]:
    return tuple(lines[seq] for seq in seqs if seq in lines)
