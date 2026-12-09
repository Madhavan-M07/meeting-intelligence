"""Interfaces the services depend on. Implementations live in db/ and ai/ and satisfy these
structurally, so inner layers never import from services.
"""

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from types import TracebackType
from typing import Any, Protocol
from uuid import UUID

from app.domain.chat import ChatMessage
from app.domain.chunk import Chunk, ChunkHit, SearchFilters
from app.domain.conversation import (
    Conversation,
    ConversationDetail,
    ConversationPage,
    Exchange,
    StoredMessage,
)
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
    MeetingLines,
    MeetingOutcomes,
    NewActionItem,
    NewDecision,
    OutcomeKind,
)
from app.domain.routing import RoutedQuestion
from app.domain.trace import QueryTrace
from app.domain.transcript import HeardAudio, Utterance, UtterancePage


class MeetingRepository(Protocol):
    async def add(self, new: NewMeeting) -> Meeting: ...

    async def get(self, meeting_id: UUID) -> Meeting | None: ...

    async def list_page(
        self, limit: int, cursor: str | None = None, title_query: str | None = None
    ) -> MeetingPage: ...

    async def utterances(
        self, meeting_id: UUID, from_seq: int, limit: int, text_query: str | None = None
    ) -> UtterancePage: ...

    async def all_utterances(self, meeting_id: UUID) -> tuple[Utterance, ...]: ...

    async def utterances_between(
        self, meeting_id: UUID, first_seq: int, last_seq: int
    ) -> tuple[Utterance, ...]: ...

    async def speaker_names(self, meeting_ids: Sequence[UUID] = ()) -> tuple[str, ...]: ...

    async def talk_time(self, meeting_id: UUID) -> tuple[SpeakerTalkTime, ...]: ...

    async def set_status(
        self, meeting_id: UUID, status: MeetingStatus, error: str | None = None
    ) -> None: ...

    async def set_summary_status(self, meeting_id: UUID, status: SummaryStatus) -> None: ...

    async def save_summary(
        self, meeting_id: UUID, summary: MeetingSummary, version: str
    ) -> None: ...

    async def fail_interrupted_summaries(self) -> int: ...

    async def delete(self, meeting_id: UUID) -> bool: ...


class OutcomeRepository(Protocol):
    """Decisions and action items, each citing its source lines (ADR 0006)."""

    async def replace_for_meeting(
        self,
        meeting_id: UUID,
        decisions: Sequence[NewDecision],
        action_items: Sequence[NewActionItem],
    ) -> None: ...

    async def for_meeting(self, meeting_id: UUID) -> MeetingOutcomes: ...

    async def cited_lines(
        self, kind: OutcomeKind, meeting_ids: Sequence[UUID] = (), person: str | None = None
    ) -> tuple[MeetingLines, ...]: ...


class ChunkRepository(Protocol):
    async def replace_for_meeting(
        self,
        meeting_id: UUID,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float]],
        embedding_model: str,
    ) -> None: ...


class ConversationRepository(Protocol):
    async def get(self, conversation_id: UUID) -> Conversation | None: ...

    async def detail(self, conversation_id: UUID) -> ConversationDetail | None: ...

    async def recent_messages(
        self, conversation_id: UUID, limit: int
    ) -> tuple[StoredMessage, ...]: ...

    async def list_page(
        self,
        limit: int,
        cursor: str | None = None,
        title_query: str | None = None,
        meeting_id: UUID | None = None,
    ) -> ConversationPage: ...

    async def save_exchange(self, exchange: Exchange) -> None: ...

    async def delete(self, conversation_id: UUID) -> bool: ...

    async def delete_about_meeting(self, meeting_id: UUID) -> int: ...


class TraceRepository(Protocol):
    async def add(self, trace: QueryTrace) -> None: ...


class UnitOfWork(Protocol):
    """One transaction: committed when the `async with` block succeeds, rolled back if it raises."""

    @property
    def meetings(self) -> MeetingRepository: ...

    @property
    def chunks(self) -> ChunkRepository: ...

    @property
    def conversations(self) -> ConversationRepository: ...

    @property
    def outcomes(self) -> OutcomeRepository: ...

    @property
    def traces(self) -> TraceRepository: ...

    async def __aenter__(self) -> "UnitOfWork": ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


class Embedder(Protocol):
    """Turns text into vectors. Documents and queries are embedded differently (ADR 0002)."""

    @property
    def model_name(self) -> str: ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class LLMClient(Protocol):
    """A language model. Raises DependencyUnavailableError when no model can answer."""

    @property
    def model_name(self) -> str: ...

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        """A reply constrained to the JSON `schema` (routing, extraction)."""
        ...

    def stream_text(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        on_model: Callable[[str], None] | None = None,
    ) -> AsyncIterator[str]:
        """The reply as it is generated, piece by piece (answers). `on_model` is told the name of
        the model that answers, once it starts (for the trace).
        """
        ...


class Retriever(Protocol):
    async def search(
        self, question: str, filters: SearchFilters | None = None, top_k: int = ...
    ) -> list[ChunkHit]:
        """The chunks most relevant to `question`, best first."""
        ...


class QuestionRouter(Protocol):
    async def route(
        self, question: str, history: Sequence[ChatMessage], known_speakers: Sequence[str]
    ) -> RoutedQuestion:
        """Never raises: falls back to a plain search route."""
        ...


class Summarizer(Protocol):
    @property
    def version(self) -> str:
        """The prompt version, stored with each summary (ADR 0006)."""
        ...

    async def summarize(self, utterances: Sequence[Utterance]) -> MeetingSummary | None:
        """None when the model's reply has no usable summary. Raises DependencyUnavailableError
        when no model answers.
        """
        ...


class Transcriber(Protocol):
    async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio:
        """The speaker turns heard in the audio. Raises UnreadableAudioError for a damaged file,
        DependencyUnavailableError when no model can transcribe it.
        """
        ...


class DatabaseProbe(Protocol):
    async def ping(self) -> None:
        """Raise DependencyUnavailableError if the database cannot be reached."""
        ...
