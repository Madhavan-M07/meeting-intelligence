"""POST /chat request and the JSON payload of each SSE event (docs/api.md, section 5)."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.domain.answer import Citation
from app.domain.chat import ChatMessage, Role
from app.domain.routing import Route
from app.services.chat import Citations, Done, Meta

# Input limits: keep prompts small and bounded whatever the client sends.
MAX_QUESTION_CHARS = 1000
MAX_HISTORY_MESSAGES = 20  # the router and the answer only look at the last 6
MAX_HISTORY_TEXT_CHARS = 4000
MAX_MEETING_FILTER = 100

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
]


class HistoryMessage(BaseModel):
    """An earlier turn of this conversation, as the client shows it."""

    role: Literal["user", "assistant"]
    text: Annotated[str, StringConstraints(max_length=MAX_HISTORY_TEXT_CHARS)]


class ChatRequest(BaseModel):
    question: Question
    history: list[HistoryMessage] = Field(default_factory=list, max_length=MAX_HISTORY_MESSAGES)
    meeting_ids: list[UUID] | None = Field(default=None, max_length=MAX_MEETING_FILTER)

    def history_messages(self) -> list[ChatMessage]:
        return [ChatMessage(Role(m.role), m.text) for m in self.history]


class Filters(BaseModel):
    speaker: str | None


class MetaEvent(BaseModel):
    route: Route
    filters: Filters
    standalone_question: str

    @classmethod
    def from_event(cls, event: Meta) -> "MetaEvent":
        routed = event.routed
        return cls(
            route=routed.route,
            filters=Filters(speaker=routed.speaker),
            standalone_question=routed.standalone_question,
        )


class TokenEvent(BaseModel):
    text: str


class CitationOut(BaseModel):
    label: str
    meeting_id: UUID
    meeting_title: str
    seq: int
    speaker: str
    start_s: float
    quote: str

    @classmethod
    def from_citation(cls, c: Citation) -> "CitationOut":
        return cls(
            label=c.label,
            meeting_id=c.meeting_id,
            meeting_title=c.meeting_title,
            seq=c.seq,
            speaker=c.speaker,
            start_s=c.start_s,
            quote=c.quote,
        )


class CitationsEvent(BaseModel):
    citations: list[CitationOut]

    @classmethod
    def from_event(cls, event: Citations) -> "CitationsEvent":
        return cls(citations=[CitationOut.from_citation(c) for c in event.citations])


class DoneEvent(BaseModel):
    answered: bool

    @classmethod
    def from_event(cls, event: Done) -> "DoneEvent":
        return cls(answered=event.answered)
