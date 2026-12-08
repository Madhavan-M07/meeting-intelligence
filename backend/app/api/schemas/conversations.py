"""Responses of the conversations endpoints (docs/api.md, section 6)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.api.schemas.chat import CitationOut
from app.domain.chat import Role
from app.domain.conversation import (
    Conversation,
    ConversationDetail,
    ConversationPage,
    StoredMessage,
)


class ConversationListItem(BaseModel):
    id: UUID
    title: str
    scope_meeting_ids: list[UUID] | None  # null = all meetings
    message_count: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_conversation(cls, c: Conversation) -> "ConversationListItem":
        return cls(
            id=c.id,
            title=c.title,
            scope_meeting_ids=list(c.scope_meeting_ids) if c.scope_meeting_ids else None,
            message_count=c.message_count,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )


class ConversationListResponse(BaseModel):
    items: list[ConversationListItem]
    next_cursor: str | None

    @classmethod
    def from_page(cls, page: ConversationPage) -> "ConversationListResponse":
        return cls(
            items=[ConversationListItem.from_conversation(c) for c in page.items],
            next_cursor=page.next_cursor,
        )


class MessageOut(BaseModel):
    role: Role
    text: str
    citations: list[CitationOut]  # empty for user messages
    answered: bool | None  # assistant only
    created_at: datetime

    @classmethod
    def from_message(cls, m: StoredMessage) -> "MessageOut":
        return cls(
            role=m.role,
            text=m.text,
            citations=[CitationOut.from_citation(c) for c in m.citations],
            answered=m.answered,
            created_at=m.created_at,
        )


class ConversationDetailResponse(ConversationListItem):
    messages: list[MessageOut]  # oldest first

    @classmethod
    def from_detail(cls, detail: ConversationDetail) -> "ConversationDetailResponse":
        item = ConversationListItem.from_conversation(detail.conversation)
        return cls(
            **item.model_dump(),
            messages=[MessageOut.from_message(m) for m in detail.messages],
        )
