"""Answering a question (docs/api.md, POST /chat): route -> retrieve -> answer -> check citations.

What the model may use depends on the route: for `decisions` and `action_items`, the lines that the
meetings' stored outcomes cite (ADR 0006), so a list is complete instead of whatever search finds,
plus the search hits, so a missed or weakly cited outcome still has its discussion in view;
for every other route, hybrid search only (ADR 0004).

Two phases, so no database connection is held while a slow model is still writing:
`prepare` does every database read (including the conversation's recent messages);
`answer` talks to the model, then saves the question and answer in one short transaction.

Memory: the conversation is saved (episodic memory) and its last few messages are given to the
router and the answer (short-term memory), so follow-ups like "and Chen?" work.

Observability: every answer is saved with a query trace (route, hits, model, latency per stage,
citation counts) and logged as one line without any text (docs/data-model.md, query_traces).
"""

import time
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from uuid import UUID, uuid4

from app.ai.answering import (
    ANSWER_PROMPT,
    HISTORY_MESSAGES,
    NOT_COVERED_ANSWER,
    answer_messages,
    cited_labels,
    valid_citations,
)
from app.ai.prompts import load_prompt
from app.domain.answer import Citation, ContextLine
from app.domain.chat import ChatMessage
from app.domain.chunk import ChunkHit, SearchFilters
from app.domain.conversation import Exchange
from app.domain.errors import ConversationNotFoundError
from app.domain.outcomes import OutcomeKind
from app.domain.routing import Route, RoutedQuestion
from app.domain.trace import QueryTrace, RetrievedChunk
from app.domain.transcript import Utterance
from app.observability.traces import log_trace
from app.services.ports import (
    ConversationRepository,
    LLMClient,
    MeetingRepository,
    QuestionRouter,
    Retriever,
    UnitOfWork,
)

# Short-term memory: how many recent messages of the conversation the models see.
SHORT_TERM_MESSAGES = HISTORY_MESSAGES
# Routes answered from stored outcomes (ADR 0006) instead of search
OUTCOME_ROUTES = {
    Route.DECISIONS: OutcomeKind.DECISIONS,
    Route.ACTION_ITEMS: OutcomeKind.ACTION_ITEMS,
}


@dataclass(frozen=True, slots=True)
class PreparedAnswer:
    question: str
    routed: RoutedQuestion
    lines: tuple[ContextLine, ...]  # what the model may use and cite
    history: tuple[ChatMessage, ...]  # short-term memory given to the models
    conversation_id: UUID
    is_new_conversation: bool  # saved (created) only once the answer is complete
    scope_meeting_ids: tuple[UUID, ...] | None  # None = all meetings
    # For the query trace:
    hits: tuple[ChunkHit, ...] = ()  # search hits, best first
    outcome_lines: int = 0  # lines taken from stored outcomes
    started_at: float = 0.0  # clock reading when the question arrived
    latency_ms: dict[str, int] = field(default_factory=dict)  # stages done so far


# The events of one answer, in the order they are sent (docs/api.md).
@dataclass(frozen=True, slots=True)
class Meta:
    routed: RoutedQuestion
    conversation_id: UUID
    history_used: int  # earlier messages the models were given


@dataclass(frozen=True, slots=True)
class Token:
    text: str


@dataclass(frozen=True, slots=True)
class Citations:
    citations: tuple[Citation, ...]


@dataclass(frozen=True, slots=True)
class Done:
    answered: bool  # False: the meetings don't cover the question (no valid citation)
    trace_id: UUID  # the saved query trace of this answer


ChatEvent = Meta | Token | Citations | Done


class ChatService:
    def __init__(
        self,
        meetings: MeetingRepository,
        conversations: ConversationRepository,
        retriever: Retriever,
        router: QuestionRouter,
        llm: LLMClient,
        unit_of_work: Callable[[], UnitOfWork],
        clock: Callable[[], float] = time.perf_counter,  # seconds; tests pass a fake clock
    ) -> None:
        self._meetings = meetings
        self._conversations = conversations
        self._retriever = retriever
        self._router = router
        self._llm = llm
        self._unit_of_work = unit_of_work  # a fresh transaction for saving, after streaming
        self._clock = clock

    async def prepare(
        self,
        question: str,
        conversation_id: UUID | None = None,
        meeting_ids: Sequence[UUID] = (),
    ) -> PreparedAnswer:
        """Route the question and fetch the transcript lines the answer may use.

        Without `conversation_id` a new conversation starts, limited to `meeting_ids` (empty: all).
        A follow-up keeps the scope its conversation started with. Raises ConversationNotFoundError.
        """
        started_at = self._clock()
        if conversation_id is None:
            history: tuple[ChatMessage, ...] = ()
            cid, is_new = uuid4(), True
            scope = tuple(meeting_ids) or None
        else:
            conversation = await self._conversations.get(conversation_id)
            if conversation is None:
                raise ConversationNotFoundError(conversation_id)
            cid, is_new, scope = conversation.id, False, conversation.scope_meeting_ids
            recent = await self._conversations.recent_messages(cid, SHORT_TERM_MESSAGES)
            history = tuple(message.as_chat_message() for message in recent)

        scope_ids = scope or ()
        speakers = await self._meetings.speaker_names(scope_ids)
        routed = await self._router.route(question, history, speakers)
        routed_at = self._clock()
        outcome_lines = await self._outcome_lines(routed, scope_ids)
        hits, found_lines = await self._search(routed, scope_ids)
        lines = merge_lines(outcome_lines, found_lines)
        return PreparedAnswer(
            question,
            routed,
            lines,
            history,
            cid,
            is_new,
            scope,
            hits=hits,
            outcome_lines=len(outcome_lines),
            started_at=started_at,
            latency_ms={
                "route": _ms(routed_at - started_at),
                "retrieve": _ms(self._clock() - routed_at),
            },
        )

    async def _outcome_lines(
        self, routed: RoutedQuestion, scope_ids: Sequence[UUID]
    ) -> tuple[ContextLine, ...]:
        """Empty for other routes, and when no stored outcome matches (e.g. a meeting
        processed before extraction existed): search alone then answers.
        """
        kind = OUTCOME_ROUTES.get(routed.route)
        if kind is None:
            return ()
        groups = await self._meetings.outcome_lines(kind, scope_ids, routed.speaker)
        return number_utterances((g.meeting_id, g.meeting_title, g.utterances) for g in groups)

    async def _search(
        self, routed: RoutedQuestion, scope_ids: Sequence[UUID]
    ) -> tuple[tuple[ChunkHit, ...], tuple[ContextLine, ...]]:
        filters = SearchFilters(
            meeting_ids=tuple(scope_ids),
            speakers=(routed.speaker,) if routed.speaker else (),
        )
        hits = tuple(await self._retriever.search(routed.standalone_question, filters))
        return hits, number_lines(hits, await self._utterances_of(hits))

    async def answer(self, prepared: PreparedAnswer) -> AsyncIterator[ChatEvent]:
        """Stream the answer, then save it. Raises DependencyUnavailableError if no model can
        answer. Nothing is saved when the answer fails or the client disconnects mid-stream.
        """
        yield Meta(prepared.routed, prepared.conversation_id, len(prepared.history))
        generating_at = self._clock()
        models: list[str] = []  # the model that answered, once it starts
        if not prepared.lines:  # nothing found: don't let the model answer from thin air
            text, citations = NOT_COVERED_ANSWER, tuple[Citation, ...]()
            yield Token(text)
        else:
            messages = answer_messages(
                prepared.routed.standalone_question, prepared.lines, prepared.history
            )
            pieces: list[str] = []
            async for piece in self._llm.stream_text(
                load_prompt(ANSWER_PROMPT), messages, on_model=models.append
            ):
                pieces.append(piece)
                yield Token(piece)
            text = "".join(pieces)
            citations = tuple(valid_citations(text, prepared.lines))

        answered = bool(citations)
        exchange = Exchange(
            conversation_id=prepared.conversation_id,
            is_new_conversation=prepared.is_new_conversation,
            scope_meeting_ids=prepared.scope_meeting_ids,
            question=prepared.question,
            answer=text,
            citations=citations,
            answered=answered,
        )
        now = self._clock()
        trace = QueryTrace(
            id=uuid4(),
            message_id=exchange.answer_id,
            standalone_question=prepared.routed.standalone_question,
            route=prepared.routed.route,
            speaker=prepared.routed.speaker,
            scope_meeting_ids=prepared.scope_meeting_ids or (),
            retrieved=tuple(
                RetrievedChunk(hit.chunk_id, hit.meeting_id, hit.score) for hit in prepared.hits
            ),
            outcome_lines=prepared.outcome_lines,
            context_lines=len(prepared.lines),
            answer_model=models[0] if models else None,
            latency_ms={
                **prepared.latency_ms,
                "generate": _ms(now - generating_at),
                "total": _ms(now - prepared.started_at),
            },
            answered=answered,
            citations=len(citations),
            invalid_citations=len(cited_labels(text)) - len(citations),
        )
        async with self._unit_of_work() as uow:  # "done" means it is remembered
            await uow.conversations.save_exchange(exchange)
            await uow.traces.add(trace)
        log_trace(trace)
        yield Citations(citations)
        yield Done(answered=answered, trace_id=trace.id)

    async def _utterances_of(self, hits: Sequence[ChunkHit]) -> list[tuple[Utterance, ...]]:
        return [
            await self._meetings.utterances_between(hit.meeting_id, hit.first_seq, hit.last_seq)
            for hit in hits
        ]


def _ms(seconds: float) -> int:
    return round(seconds * 1000)


def number_lines(
    hits: Sequence[ChunkHit], utterances: Sequence[Sequence[Utterance]]
) -> tuple[ContextLine, ...]:
    """Label the found lines S1, S2, ... Chunks overlap by one utterance, so each line is kept
    once. Meetings come in the order of their best chunk; lines in transcript order.
    """
    titles: dict[UUID, str] = {}
    lines_by_meeting: dict[UUID, dict[int, Utterance]] = {}
    for hit, chunk_lines in zip(hits, utterances, strict=True):
        titles.setdefault(hit.meeting_id, hit.meeting_title)
        lines = lines_by_meeting.setdefault(hit.meeting_id, {})
        for utterance in chunk_lines:
            lines[utterance.seq] = utterance
    return number_utterances(
        (meeting_id, titles[meeting_id], [lines[seq] for seq in sorted(lines)])
        for meeting_id, lines in lines_by_meeting.items()
    )


def merge_lines(*line_sets: Sequence[ContextLine]) -> tuple[ContextLine, ...]:
    """One context from several: each line once, meetings in order of first appearance, lines in
    transcript order, relabelled S1, S2, ...
    """
    by_meeting: dict[UUID, dict[int, ContextLine]] = {}
    for lines in line_sets:
        for line in lines:
            by_meeting.setdefault(line.meeting_id, {}).setdefault(line.seq, line)
    ordered = [lines[seq] for lines in by_meeting.values() for seq in sorted(lines)]
    return tuple(replace(line, label=f"S{n}") for n, line in enumerate(ordered, start=1))


def number_utterances(
    groups: Iterable[tuple[UUID, str, Sequence[Utterance]]],
) -> tuple[ContextLine, ...]:
    """Label lines S1, S2, ... across meetings, keeping the given order."""
    numbered: list[ContextLine] = []
    for meeting_id, title, utterances in groups:
        for u in utterances:
            label = f"S{len(numbered) + 1}"
            numbered.append(
                ContextLine(label, meeting_id, title, u.seq, u.speaker, u.start_s, u.text)
            )
    return tuple(numbered)
