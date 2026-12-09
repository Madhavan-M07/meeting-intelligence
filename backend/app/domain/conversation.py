"""Saved conversations: the assistant's episodic memory (what was asked, and what it answered)."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from app.domain.answer import Citation
from app.domain.chat import ChatMessage, Role

# The title is the first question, shortened.
MAX_TITLE_CHARS = 80


def conversation_title(first_question: str) -> str:
    text = " ".join(first_question.split())
    return text if len(text) <= MAX_TITLE_CHARS else text[: MAX_TITLE_CHARS - 1].rstrip() + "…"


@dataclass(frozen=True, slots=True)
class Conversation:
    id: UUID
    title: str
    scope_meeting_ids: tuple[UUID, ...] | None  # None = all meetings
    message_count: int
    created_at: datetime
    updated_at: datetime  # time of the last message


@dataclass(frozen=True, slots=True)
class StoredMessage:
    role: Role
    text: str
    citations: tuple[Citation, ...]  # assistant only
    answered: bool | None  # assistant only: False = the meetings did not cover it
    created_at: datetime

    def as_chat_message(self) -> ChatMessage:
        return ChatMessage(self.role, self.text)


@dataclass(frozen=True, slots=True)
class ConversationDetail:
    conversation: Conversation
    messages: tuple[StoredMessage, ...]  # oldest first


@dataclass(frozen=True, slots=True)
class ConversationPage:
    items: tuple[Conversation, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class Exchange:
    """One question and its finished answer, saved together."""

    conversation_id: UUID
    is_new_conversation: bool
    scope_meeting_ids: tuple[UUID, ...] | None
    question: str
    answer: str
    citations: tuple[Citation, ...]
    answered: bool
    answer_id: UUID = field(default_factory=uuid4)  # the saved answer message; traces refer to it
