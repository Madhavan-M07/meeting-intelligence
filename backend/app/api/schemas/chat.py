"""POST /chat request and the JSON payload of each SSE event (docs/api.md, section 5)."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.domain.answer import Citation
from app.domain.routing import Route
from app.services.chat import Citations, Done, Meta

# Input limits: keep prompts small and bounded whatever the client sends.
MAX_QUESTION_CHARS = 1000
MAX_MEETING_FILTER = 100

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
]


class ChatRequest(BaseModel):
    question: Question
    conversation_id: UUID | None = Field(
        default=None,
        description="Continue this saved conversation. Leave out to start a new one "
        "(its id comes back in the `meta` event).",
    )
    meeting_ids: list[UUID] | None = Field(
        default=None,
        max_length=MAX_MEETING_FILTER,
        description="Limit a new conversation to these meetings (all if missing). "
        "A follow-up keeps the scope its conversation started with.",
    )


class Filters(BaseModel):
    speaker: str | None


class MetaEvent(BaseModel):
    conversation_id: UUID
    route: Route
    filters: Filters
    standalone_question: str
    history_used: int  # earlier messages the models were given (short-term memory)

    @classmethod
    def from_event(cls, event: Meta) -> "MetaEvent":
        routed = event.routed
        return cls(
            conversation_id=event.conversation_id,
            route=routed.route,
            filters=Filters(speaker=routed.speaker),
            standalone_question=routed.standalone_question,
            history_used=event.history_used,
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
    trace_id: UUID  # the query trace of this answer: quote it when reporting a bad answer

    @classmethod
    def from_event(cls, event: Done) -> "DoneEvent":
        return cls(answered=event.answered, trace_id=event.trace_id)
