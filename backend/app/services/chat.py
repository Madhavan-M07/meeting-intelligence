"""Answering a question (docs/api.md, POST /chat): route -> retrieve -> answer -> check citations.

Two phases, so no database connection is held while a slow model is still writing:
`prepare` does every database read; `answer` only talks to the model.
"""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from uuid import UUID

from app.ai.answering import ANSWER_PROMPT, NOT_COVERED_ANSWER, answer_messages, valid_citations
from app.ai.prompts import load_prompt
from app.domain.answer import Citation, ContextLine
from app.domain.chat import ChatMessage
from app.domain.chunk import ChunkHit, SearchFilters
from app.domain.routing import RoutedQuestion
from app.domain.transcript import Utterance
from app.services.ports import LLMClient, MeetingRepository, QuestionRouter, Retriever


@dataclass(frozen=True, slots=True)
class PreparedAnswer:
    routed: RoutedQuestion
    lines: tuple[ContextLine, ...]  # what the model may use and cite
    history: tuple[ChatMessage, ...]


# The events of one answer, in the order they are sent (docs/api.md).
@dataclass(frozen=True, slots=True)
class Meta:
    routed: RoutedQuestion


@dataclass(frozen=True, slots=True)
class Token:
    text: str


@dataclass(frozen=True, slots=True)
class Citations:
    citations: tuple[Citation, ...]


@dataclass(frozen=True, slots=True)
class Done:
    answered: bool  # False: the meetings don't cover the question (no valid citation)


ChatEvent = Meta | Token | Citations | Done


class ChatService:
    def __init__(
        self,
        meetings: MeetingRepository,
        retriever: Retriever,
        router: QuestionRouter,
        llm: LLMClient,
    ) -> None:
        self._meetings = meetings
        self._retriever = retriever
        self._router = router
        self._llm = llm

    async def prepare(
        self, question: str, history: Sequence[ChatMessage], meeting_ids: Sequence[UUID] = ()
    ) -> PreparedAnswer:
        """Route the question and fetch the transcript lines the answer may use."""
        speakers = await self._meetings.speaker_names(meeting_ids)
        routed = await self._router.route(question, history, speakers)
        # Until stored outcomes exist (extraction milestone), every route is answered from search.
        filters = SearchFilters(
            meeting_ids=tuple(meeting_ids),
            speakers=(routed.speaker,) if routed.speaker else (),
        )
        hits = await self._retriever.search(routed.standalone_question, filters)
        lines = number_lines(hits, await self._utterances_of(hits))
        return PreparedAnswer(routed, lines, tuple(history))

    async def answer(self, prepared: PreparedAnswer) -> AsyncIterator[ChatEvent]:
        """Stream the answer. Raises DependencyUnavailableError if no model can answer."""
        yield Meta(prepared.routed)
        if not prepared.lines:  # nothing found: don't let the model answer from thin air
            yield Token(NOT_COVERED_ANSWER)
            yield Citations(())
            yield Done(answered=False)
            return

        messages = answer_messages(
            prepared.routed.standalone_question, prepared.lines, prepared.history
        )
        pieces: list[str] = []
        async for text in self._llm.stream_text(load_prompt(ANSWER_PROMPT), messages):
            pieces.append(text)
            yield Token(text)

        citations = valid_citations("".join(pieces), prepared.lines)
        yield Citations(tuple(citations))
        yield Done(answered=bool(citations))

    async def _utterances_of(self, hits: Sequence[ChunkHit]) -> list[tuple[Utterance, ...]]:
        return [
            await self._meetings.utterances_between(hit.meeting_id, hit.first_seq, hit.last_seq)
            for hit in hits
        ]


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

    numbered: list[ContextLine] = []
    for meeting_id, lines in lines_by_meeting.items():
        for seq in sorted(lines):
            u = lines[seq]
            label = f"S{len(numbered) + 1}"
            numbered.append(
                ContextLine(
                    label, meeting_id, titles[meeting_id], seq, u.speaker, u.start_s, u.text
                )
            )
    return tuple(numbered)
