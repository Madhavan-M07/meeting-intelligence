"""Saved conversations (episodic memory): list, open and forget them."""

from uuid import UUID

from app.domain.conversation import ConversationDetail, ConversationPage
from app.domain.errors import ConversationNotFoundError
from app.services.ports import ConversationRepository


class ConversationService:
    def __init__(self, conversations: ConversationRepository) -> None:
        self._conversations = conversations

    async def list_conversations(
        self,
        limit: int,
        cursor: str | None = None,
        title_query: str | None = None,
        meeting_id: UUID | None = None,
    ) -> ConversationPage:
        """Most recently active first; `meeting_id` keeps the chats about that meeting.
        Raises InvalidCursorError for a cursor we did not make.
        """
        query = title_query.strip() if title_query else None
        return await self._conversations.list_page(limit, cursor, query or None, meeting_id)

    async def get_conversation(self, conversation_id: UUID) -> ConversationDetail:
        """Every message, oldest first. Raises ConversationNotFoundError."""
        detail = await self._conversations.detail(conversation_id)
        if detail is None:
            raise ConversationNotFoundError(conversation_id)
        return detail

    async def delete_conversation(self, conversation_id: UUID) -> None:
        """Raises ConversationNotFoundError."""
        if not await self._conversations.delete(conversation_id):
            raise ConversationNotFoundError(conversation_id)
