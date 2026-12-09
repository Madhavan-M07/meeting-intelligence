"""Postgres storage for conversations and their messages. Returns domain objects, never ORM rows.

Methods don't commit: the caller owns the transaction.
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import delete, func, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConversationRow, MessageRow
from app.db.query_helpers import decode_cursor, encode_cursor, escape_like
from app.domain.answer import Citation
from app.domain.chat import Role
from app.domain.conversation import (
    Conversation,
    ConversationDetail,
    ConversationPage,
    Exchange,
    StoredMessage,
    conversation_title,
)


class SqlConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, conversation_id: UUID) -> Conversation | None:
        row = await self._session.get(ConversationRow, conversation_id)
        if row is None:
            return None
        counts = await self._message_counts([row.id])
        return _to_conversation(row, counts.get(row.id, 0))

    async def detail(self, conversation_id: UUID) -> ConversationDetail | None:
        conversation = await self.get(conversation_id)
        if conversation is None:
            return None
        rows = await self._session.scalars(
            select(MessageRow)
            .where(MessageRow.conversation_id == conversation_id)
            .order_by(MessageRow.position)
        )
        return ConversationDetail(conversation, tuple(_to_message(r) for r in rows))

    async def recent_messages(self, conversation_id: UUID, limit: int) -> tuple[StoredMessage, ...]:
        """The last `limit` messages, oldest first: the short-term memory of the next answer."""
        rows = (
            await self._session.scalars(
                select(MessageRow)
                .where(MessageRow.conversation_id == conversation_id)
                .order_by(MessageRow.position.desc())
                .limit(limit)
            )
        ).all()
        return tuple(_to_message(r) for r in reversed(rows))

    async def list_page(
        self,
        limit: int,
        cursor: str | None = None,
        title_query: str | None = None,
        meeting_id: UUID | None = None,
    ) -> ConversationPage:
        """Most recently active first. Pass the returned `next_cursor` for the following page.
        `meeting_id` keeps the conversations about that meeting (it is in their scope).
        """
        query = select(ConversationRow).order_by(
            ConversationRow.updated_at.desc(), ConversationRow.id.desc()
        )
        if title_query:
            query = query.where(
                ConversationRow.title.ilike(f"%{escape_like(title_query)}%", escape="\\")
            )
        if meeting_id is not None:
            query = query.where(ConversationRow.scope_meeting_ids.contains([meeting_id]))
        if cursor is not None:
            updated_at, conversation_id = decode_cursor(cursor)
            query = query.where(
                tuple_(ConversationRow.updated_at, ConversationRow.id)
                < tuple_(updated_at, conversation_id)
            )
        rows = (await self._session.scalars(query.limit(limit + 1))).all()

        page, has_more = rows[:limit], len(rows) > limit
        counts = await self._message_counts([r.id for r in page])
        last = page[-1] if page else None
        return ConversationPage(
            items=tuple(_to_conversation(r, counts.get(r.id, 0)) for r in page),
            next_cursor=encode_cursor(last.updated_at, last.id) if has_more and last else None,
        )

    async def save_exchange(self, exchange: Exchange) -> None:
        """Store a question and its answer; creates the conversation on its first exchange."""
        cid = exchange.conversation_id
        if exchange.is_new_conversation:
            scope = list(exchange.scope_meeting_ids) if exchange.scope_meeting_ids else None
            self._session.add(
                ConversationRow(
                    id=cid, title=conversation_title(exchange.question), scope_meeting_ids=scope
                )
            )
            await self._session.flush()
            next_position = 0
        else:
            await self._session.execute(
                update(ConversationRow)
                .where(ConversationRow.id == cid)
                .values(updated_at=func.now())
            )
            last = await self._session.scalar(
                select(func.max(MessageRow.position)).where(MessageRow.conversation_id == cid)
            )
            next_position = 0 if last is None else last + 1

        await self._session.execute(
            insert(MessageRow),
            [
                {
                    "id": uuid4(),  # both rows need the same keys; the answer's id is known
                    "conversation_id": cid,
                    "position": next_position,
                    "role": Role.USER.value,
                    "content": exchange.question,
                },
                {
                    "id": exchange.answer_id,
                    "conversation_id": cid,
                    "position": next_position + 1,
                    "role": Role.ASSISTANT.value,
                    "content": exchange.answer,
                    "citations": [_citation_json(c) for c in exchange.citations],
                    "answered": exchange.answered,
                },
            ],
        )

    async def delete(self, conversation_id: UUID) -> bool:
        """Forget a conversation and its messages. False if it did not exist."""
        result = await self._session.execute(
            delete(ConversationRow)
            .where(ConversationRow.id == conversation_id)
            .returning(ConversationRow.id)
        )
        return result.first() is not None

    async def delete_about_meeting(self, meeting_id: UUID) -> int:
        """Forget the conversations limited to this one meeting. Returns how many.
        Conversations across several meetings (or all of them) are kept.
        """
        result = await self._session.execute(
            delete(ConversationRow)
            .where(ConversationRow.scope_meeting_ids == [meeting_id])
            .returning(ConversationRow.id)
        )
        return len(result.all())

    async def _message_counts(self, conversation_ids: Sequence[UUID]) -> dict[UUID, int]:
        if not conversation_ids:
            return {}
        rows = await self._session.execute(
            select(MessageRow.conversation_id, func.count())
            .where(MessageRow.conversation_id.in_(conversation_ids))
            .group_by(MessageRow.conversation_id)
        )
        return {cid: count for cid, count in rows}


def _to_conversation(row: ConversationRow, message_count: int) -> Conversation:
    return Conversation(
        id=row.id,
        title=row.title,
        scope_meeting_ids=tuple(row.scope_meeting_ids) if row.scope_meeting_ids else None,
        message_count=message_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_message(row: MessageRow) -> StoredMessage:
    return StoredMessage(
        role=Role(row.role),
        text=row.content,
        citations=tuple(_citation_from_json(c) for c in row.citations or ()),
        answered=row.answered,
        created_at=row.created_at,
    )


def _citation_json(citation: Citation) -> dict[str, Any]:
    return {
        "label": citation.label,
        "meeting_id": str(citation.meeting_id),
        "meeting_title": citation.meeting_title,
        "seq": citation.seq,
        "speaker": citation.speaker,
        "start_s": citation.start_s,
        "quote": citation.quote,
    }


def _citation_from_json(data: dict[str, Any]) -> Citation:
    return Citation(
        label=str(data["label"]),
        meeting_id=UUID(str(data["meeting_id"])),
        meeting_title=str(data["meeting_title"]),
        seq=int(data["seq"]),
        speaker=str(data["speaker"]),
        start_s=float(data["start_s"]),
        quote=str(data["quote"]),
    )
