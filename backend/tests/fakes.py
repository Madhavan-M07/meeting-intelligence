"""In-memory fakes for the service interfaces in app/services/ports.py. No database, no network."""

import zlib
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, NamedTuple
from uuid import UUID, uuid4

from app.domain.chat import ChatMessage, Role
from app.domain.chunk import Chunk, ChunkHit, SearchFilters
from app.domain.conversation import (
    Conversation,
    ConversationDetail,
    ConversationPage,
    Exchange,
    StoredMessage,
    conversation_title,
)
from app.domain.errors import DependencyUnavailableError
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
    NewActionItem,
    NewDecision,
    OutcomeKind,
    OutcomeSource,
)
from app.domain.routing import Route, RoutedQuestion
from app.domain.trace import QueryTrace
from app.domain.transcript import AudioSegment, HeardAudio, Transcript, Utterance, UtterancePage


class FakeMeetingRepository:
    def __init__(self) -> None:
        self.meetings: dict[UUID, Meeting] = {}
        self.added: list[NewMeeting] = []
        self.transcripts: dict[UUID, Transcript] = {}
        self.summary_versions: dict[UUID, str] = {}

    async def add(self, new: NewMeeting) -> Meeting:
        now = datetime.now(UTC)
        meeting = Meeting(
            id=uuid4(),
            title=new.title,
            meeting_date=new.meeting_date,
            source_filename=new.source_filename,
            source_format=new.transcript.source_format,
            status=MeetingStatus.PROCESSING,
            error=None,
            duration_s=new.transcript.duration_s,
            speakers=tuple(new.transcript.speakers),
            summary=None,
            topics=(),
            summary_status=SummaryStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        self.meetings[meeting.id] = meeting
        self.transcripts[meeting.id] = new.transcript
        self.added.append(new)
        return meeting

    async def get(self, meeting_id: UUID) -> Meeting | None:
        return self.meetings.get(meeting_id)

    async def list_page(
        self, limit: int, cursor: str | None = None, title_query: str | None = None
    ) -> MeetingPage:
        matching = [
            m
            for m in self.meetings.values()
            if not title_query or title_query.lower() in m.title.lower()
        ]
        newest_first = sorted(matching, key=lambda m: m.created_at, reverse=True)
        return MeetingPage(items=tuple(newest_first[:limit]), next_cursor=None)

    async def utterances(
        self, meeting_id: UUID, from_seq: int, limit: int, text_query: str | None = None
    ) -> UtterancePage:
        matching = [
            u
            for u in self.transcripts[meeting_id].utterances
            if u.seq >= from_seq and (not text_query or text_query.lower() in u.text.lower())
        ]
        page = matching[:limit]
        has_more = len(matching) > limit
        return UtterancePage(tuple(page), page[-1].seq + 1 if has_more else None)

    async def all_utterances(self, meeting_id: UUID) -> tuple[Utterance, ...]:
        return self.transcripts[meeting_id].utterances

    async def utterances_between(
        self, meeting_id: UUID, first_seq: int, last_seq: int
    ) -> tuple[Utterance, ...]:
        return tuple(
            u for u in self.transcripts[meeting_id].utterances if first_seq <= u.seq <= last_seq
        )

    async def speaker_names(self, meeting_ids: Sequence[UUID] = ()) -> tuple[str, ...]:
        names = {
            u.speaker
            for meeting_id, transcript in self.transcripts.items()
            if self.meetings[meeting_id].status is MeetingStatus.READY
            and (not meeting_ids or meeting_id in meeting_ids)
            for u in transcript.utterances
        }
        return tuple(sorted(names))

    async def talk_time(self, meeting_id: UUID) -> tuple[SpeakerTalkTime, ...]:
        totals: dict[str, tuple[float, int]] = {}
        for u in self.transcripts[meeting_id].utterances:
            seconds = (u.end_s if u.end_s is not None else u.start_s) - u.start_s
            spoken, count = totals.get(u.speaker, (0.0, 0))
            totals[u.speaker] = (spoken + seconds, count + 1)
        return tuple(SpeakerTalkTime(name, round(s, 1), n) for name, (s, n) in totals.items())

    async def set_status(
        self, meeting_id: UUID, status: MeetingStatus, error: str | None = None
    ) -> None:
        self.meetings[meeting_id] = replace(self.meetings[meeting_id], status=status, error=error)

    async def set_summary_status(self, meeting_id: UUID, status: SummaryStatus) -> None:
        self.meetings[meeting_id] = replace(self.meetings[meeting_id], summary_status=status)

    async def save_summary(self, meeting_id: UUID, summary: MeetingSummary, version: str) -> None:
        self.summary_versions[meeting_id] = version
        self.meetings[meeting_id] = replace(
            self.meetings[meeting_id],
            summary=summary.text,
            topics=summary.topics,
            summary_status=SummaryStatus.READY,
        )

    async def fail_interrupted_summaries(self) -> int:
        interrupted = [
            m
            for m in self.meetings.values()
            if m.status is MeetingStatus.READY and m.summary_status is SummaryStatus.PENDING
        ]
        for m in interrupted:
            await self.set_summary_status(m.id, SummaryStatus.FAILED)
        return len(interrupted)

    async def delete(self, meeting_id: UUID) -> bool:
        self.transcripts.pop(meeting_id, None)
        self.summary_versions.pop(meeting_id, None)
        return self.meetings.pop(meeting_id, None) is not None


class FakeChunkRepository:
    def __init__(self) -> None:
        self.stored: dict[UUID, list[tuple[Chunk, list[float], str]]] = {}

    async def replace_for_meeting(
        self,
        meeting_id: UUID,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float]],
        embedding_model: str,
    ) -> None:
        self.stored[meeting_id] = [
            (c, list(v), embedding_model) for c, v in zip(chunks, vectors, strict=True)
        ]


class FakeEmbedder:
    """Deterministic vectors without a model: a hashed bag of words, so shared words → similar."""

    def __init__(self, dimension: int = 384, fail: bool = False) -> None:
        self.dimension = dimension
        self.fail = fail
        self.documents: list[str] = []

    @property
    def model_name(self) -> str:
        return "fake-embedder"

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if self.fail:
            raise RuntimeError("embedding model unavailable")
        self.documents.extend(texts)
        return [self._vector(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def _vector(self, text: str) -> list[float]:
        values = [0.0] * self.dimension
        for word in text.lower().split():
            values[zlib.crc32(word.encode()) % self.dimension] += 1.0
        values[0] += 1e-6  # never an all-zero vector
        return values


class FakeConversationRepository:
    """Conversations in a dict; messages kept in order."""

    def __init__(self) -> None:
        self.conversations: dict[UUID, Conversation] = {}
        self.messages: dict[UUID, list[StoredMessage]] = {}
        self.exchanges: list[Exchange] = []  # as saved, in order

    async def get(self, conversation_id: UUID) -> Conversation | None:
        conversation = self.conversations.get(conversation_id)
        if conversation is None:
            return None
        return replace(conversation, message_count=len(self.messages[conversation_id]))

    async def detail(self, conversation_id: UUID) -> ConversationDetail | None:
        conversation = await self.get(conversation_id)
        if conversation is None:
            return None
        return ConversationDetail(conversation, tuple(self.messages[conversation_id]))

    async def recent_messages(self, conversation_id: UUID, limit: int) -> tuple[StoredMessage, ...]:
        return tuple(self.messages[conversation_id][-limit:])

    async def list_page(
        self,
        limit: int,
        cursor: str | None = None,
        title_query: str | None = None,
        meeting_id: UUID | None = None,
    ) -> ConversationPage:
        matching = [
            c
            for c in self.conversations.values()
            if (not title_query or title_query.lower() in c.title.lower())
            and (meeting_id is None or meeting_id in (c.scope_meeting_ids or ()))
        ]
        newest = sorted(matching, key=lambda c: c.updated_at, reverse=True)[:limit]
        return ConversationPage(
            tuple(replace(c, message_count=len(self.messages[c.id])) for c in newest), None
        )

    async def save_exchange(self, exchange: Exchange) -> None:
        self.exchanges.append(exchange)
        now = datetime.now(UTC)
        cid = exchange.conversation_id
        if exchange.is_new_conversation:
            self.conversations[cid] = Conversation(
                cid, conversation_title(exchange.question), exchange.scope_meeting_ids, 0, now, now
            )
            self.messages[cid] = []
        else:
            self.conversations[cid] = replace(self.conversations[cid], updated_at=now)
        self.messages[cid] += [
            StoredMessage(Role.USER, exchange.question, (), None, now),
            StoredMessage(
                Role.ASSISTANT, exchange.answer, exchange.citations, exchange.answered, now
            ),
        ]

    async def delete(self, conversation_id: UUID) -> bool:
        self.messages.pop(conversation_id, None)
        return self.conversations.pop(conversation_id, None) is not None

    async def delete_about_meeting(self, meeting_id: UUID) -> int:
        about = [
            cid
            for cid, c in self.conversations.items()
            if tuple(c.scope_meeting_ids or ()) == (meeting_id,)
        ]
        for cid in about:
            await self.delete(cid)
        return len(about)


class SavedOutcomes(NamedTuple):
    decisions: tuple[NewDecision, ...]
    action_items: tuple[NewActionItem, ...]


class FakeOutcomeRepository:
    """Outcomes kept per meeting; reads the transcripts and statuses of the fake meetings."""

    def __init__(self, meetings: FakeMeetingRepository) -> None:
        self._meetings = meetings
        self.saved: dict[UUID, SavedOutcomes] = {}

    async def replace_for_meeting(
        self,
        meeting_id: UUID,
        decisions: Sequence[NewDecision],
        action_items: Sequence[NewActionItem],
    ) -> None:
        self.saved[meeting_id] = SavedOutcomes(tuple(decisions), tuple(action_items))

    async def for_meeting(self, meeting_id: UUID) -> MeetingOutcomes:
        saved = self.saved.get(meeting_id)
        if saved is None:
            return MeetingOutcomes()
        lines = {u.seq: u for u in self._meetings.transcripts[meeting_id].utterances}

        def sources(seqs: Sequence[int]) -> tuple[OutcomeSource, ...]:
            return tuple(OutcomeSource(s, lines[s].speaker, lines[s].start_s) for s in seqs)

        return MeetingOutcomes(
            decisions=tuple(
                Decision(uuid4(), d.text, d.made_by, sources(d.source_seqs))
                for d in saved.decisions
            ),
            action_items=tuple(
                ActionItem(
                    uuid4(),
                    a.task,
                    a.owner,
                    a.due_text,
                    ActionItemStatus.OPEN,
                    sources(a.source_seqs),
                )
                for a in saved.action_items
            ),
        )

    async def cited_lines(
        self, kind: OutcomeKind, meeting_ids: Sequence[UUID] = (), person: str | None = None
    ) -> tuple[MeetingLines, ...]:
        groups = []
        for meeting_id, saved in self.saved.items():
            meeting = self._meetings.meetings[meeting_id]
            if meeting.status is not MeetingStatus.READY or (
                meeting_ids and meeting_id not in meeting_ids
            ):
                continue
            if kind is OutcomeKind.DECISIONS:
                cited = [
                    d.source_seqs for d in saved.decisions if not person or person in d.made_by
                ]
            else:
                cited = [
                    a.source_seqs for a in saved.action_items if not person or a.owner == person
                ]
            seqs = {seq for item in cited for seq in item}
            if seqs:
                lines = tuple(
                    u for u in self._meetings.transcripts[meeting_id].utterances if u.seq in seqs
                )
                groups.append(MeetingLines(meeting_id, meeting.title, lines))
        return tuple(groups)


class FakeTraceRepository:
    """Keeps added traces in a list."""

    def __init__(self) -> None:
        self.traces: list[QueryTrace] = []

    async def add(self, trace: QueryTrace) -> None:
        self.traces.append(trace)


class FakeUnitOfWork:
    """Shares one set of fake repositories; counts commits and rollbacks."""

    def __init__(
        self,
        meetings: FakeMeetingRepository,
        chunks: FakeChunkRepository | None = None,
        conversations: FakeConversationRepository | None = None,
        traces: FakeTraceRepository | None = None,
    ) -> None:
        self._meetings = meetings
        self._chunks = chunks or FakeChunkRepository()
        self._conversations = conversations or FakeConversationRepository()
        self._traces = traces if traces is not None else FakeTraceRepository()
        self._outcomes = FakeOutcomeRepository(meetings)
        self.commits = 0
        self.rollbacks = 0

    @property
    def meetings(self) -> FakeMeetingRepository:
        return self._meetings

    @property
    def chunks(self) -> FakeChunkRepository:
        return self._chunks

    @property
    def conversations(self) -> FakeConversationRepository:
        return self._conversations

    @property
    def traces(self) -> FakeTraceRepository:
        return self._traces

    @property
    def outcomes(self) -> FakeOutcomeRepository:
        return self._outcomes

    async def __aenter__(self) -> "FakeUnitOfWork":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if exc_type is None:
            self.commits += 1
        else:
            self.rollbacks += 1


class FakeSummarizer:
    """Returns a fixed summary; `empty` = no usable reply; `fail` raises like every model down."""

    def __init__(self, empty: bool = False, fail: bool = False) -> None:
        self.summary = None if empty else MeetingSummary("Ship Friday if QA agrees.", ("QA",))
        self.fail = fail
        self.inputs: list[list[Utterance]] = []

    @property
    def version(self) -> str:
        return "fake_summary_v1"

    async def summarize(self, utterances: Sequence[Utterance]) -> MeetingSummary | None:
        self.inputs.append(list(utterances))
        if self.fail:
            raise DependencyUnavailableError("llm")
        return self.summary


class FakeProcessor:
    """Records which meetings were scheduled for background processing or a new summary."""

    def __init__(self) -> None:
        self.processed: list[UUID] = []
        self.summarized: list[UUID] = []

    async def process(self, meeting_id: UUID) -> None:
        self.processed.append(meeting_id)

    async def summarize(self, meeting_id: UUID) -> None:
        self.summarized.append(meeting_id)


class FakeLLMClient:
    """Scripted replies; records every call. `fail` makes every call raise like a dead model."""

    def __init__(
        self,
        json_reply: dict[str, Any] | None = None,
        text_pieces: Sequence[str] = ("An answer.",),
        fail: bool = False,
    ) -> None:
        self.json_reply = json_reply or {}
        self.text_pieces = list(text_pieces)
        self.fail = fail
        self.calls: list[tuple[str, str, list[ChatMessage]]] = []

    @property
    def model_name(self) -> str:
        return "fake-llm"

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        self.calls.append(("json", system, list(messages)))
        if self.fail:
            raise DependencyUnavailableError("llm")
        return self.json_reply

    async def stream_text(
        self,
        system: str,
        messages: Sequence[ChatMessage],
        on_model: Callable[[str], None] | None = None,
    ) -> AsyncIterator[str]:
        self.calls.append(("text", system, list(messages)))
        if self.fail:
            raise DependencyUnavailableError("llm")
        if on_model is not None:
            on_model(self.model_name)
        for piece in self.text_pieces:
            yield piece


class FakeRetriever:
    """Returns fixed hits and records each search."""

    def __init__(self, hits: Sequence[ChunkHit] = ()) -> None:
        self.hits = list(hits)
        self.searches: list[tuple[str, SearchFilters | None]] = []

    async def search(
        self, question: str, filters: SearchFilters | None = None, top_k: int = 6
    ) -> list[ChunkHit]:
        self.searches.append((question, filters))
        return self.hits[:top_k]


class FakeRouter:
    """Routes every question the same way; records what it was given."""

    def __init__(self, routed: RoutedQuestion | None = None) -> None:
        self.routed = routed
        self.calls: list[tuple[str, list[ChatMessage], list[str]]] = []

    async def route(
        self, question: str, history: Sequence[ChatMessage], known_speakers: Sequence[str]
    ) -> RoutedQuestion:
        self.calls.append((question, list(history), list(known_speakers)))
        return self.routed or RoutedQuestion(Route.FACTUAL_QA, None, question)


class FakeTranscriber:
    """Returns fixed speaker turns, or fails like an unreachable model."""

    def __init__(
        self,
        segments: Sequence[AudioSegment] = (),
        fail: bool = False,
        model: str = "fake-transcriber",
        speakers_separated: bool = True,
    ) -> None:
        self.segments = tuple(segments)
        self.fail = fail
        self.model = model
        self.speakers_separated = speakers_separated
        self.calls: list[tuple[bytes, str]] = []

    async def transcribe(self, audio: bytes, mime_type: str) -> HeardAudio:
        self.calls.append((audio, mime_type))
        if self.fail:
            raise DependencyUnavailableError(f"transcription model {self.model}")
        return HeardAudio(self.segments, self.model, self.speakers_separated)
