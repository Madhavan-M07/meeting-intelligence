from collections.abc import Callable, Sequence
from datetime import date
from uuid import UUID

import pytest

from app.ai.answering import NOT_COVERED_ANSWER
from app.domain.answer import ContextLine
from app.domain.chat import ChatMessage, Role
from app.domain.chunk import ChunkHit
from app.domain.errors import ConversationNotFoundError, DependencyUnavailableError
from app.domain.meeting import MeetingStatus, MeetingSummary, NewMeeting
from app.domain.outcomes import NewActionItem, NewDecision
from app.domain.routing import Route, RoutedQuestion
from app.ingestion.txt_parser import parse_txt
from app.services.chat import (
    ChatEvent,
    ChatService,
    Citations,
    Done,
    Meta,
    PreparedAnswer,
    Token,
    merge_lines,
)
from tests.fakes import (
    FakeConversationRepository,
    FakeLLMClient,
    FakeMeetingRepository,
    FakeRetriever,
    FakeRouter,
    FakeTraceRepository,
    FakeUnitOfWork,
)

pytestmark = pytest.mark.anyio

TRANSCRIPT = (
    "[00:00:01] Priya: Let's ship the beta on Friday.\n"
    "[00:00:09] Bob: QA needs two more days.\n"
    "[00:00:15] Priya: Then Monday.\n"
    "[00:00:20] Marco: Sales wants SSO.\n"
)


async def ready_meeting(repository: FakeMeetingRepository) -> UUID:
    meeting = await repository.add(
        NewMeeting("Beta sync", date(2026, 11, 30), "beta.txt", parse_txt(TRANSCRIPT))
    )
    await repository.set_status(meeting.id, MeetingStatus.READY)
    return meeting.id


def hit(meeting_id: UUID, first: int, last: int) -> ChunkHit:
    return ChunkHit(
        uuid_for(first, last), meeting_id, "Beta sync", None, first, last, (), 0.0, 0.0, "", 0.5
    )


def uuid_for(first: int, last: int) -> UUID:
    return UUID(int=first * 100 + last)


async def events(service: ChatService, prepared: PreparedAnswer) -> list[ChatEvent]:
    return [event async for event in service.answer(prepared)]


async def setup(
    hits_for: Sequence[tuple[int, int]] = ((0, 1), (1, 2)),
    routed: RoutedQuestion | None = None,
    llm: FakeLLMClient | None = None,
    conversations: FakeConversationRepository | None = None,
) -> tuple[ChatService, FakeRetriever, FakeRouter, UUID]:
    repository = FakeMeetingRepository()
    meeting_id = await ready_meeting(repository)
    retriever = FakeRetriever([hit(meeting_id, a, b) for a, b in hits_for])
    router = FakeRouter(routed)
    conversations = conversations if conversations is not None else FakeConversationRepository()
    uow = FakeUnitOfWork(repository, conversations=conversations)
    service = ChatService(
        repository, conversations, retriever, router, llm or FakeLLMClient(), lambda: uow
    )
    return service, retriever, router, meeting_id


# --- prepare ------------------------------------------------------------------------------------


async def test_overlapping_chunks_become_unique_labelled_lines_in_order() -> None:
    service, _, _, meeting_id = await setup(hits_for=[(1, 2), (0, 1)])

    prepared = await service.prepare("When do we ship?")

    assert [(line.label, line.seq, line.speaker) for line in prepared.lines] == [
        ("S1", 0, "Priya"),
        ("S2", 1, "Bob"),  # in both chunks, kept once
        ("S3", 2, "Priya"),
    ]
    assert prepared.lines[0].meeting_id == meeting_id


async def test_router_gets_speakers_and_search_uses_its_output() -> None:
    routed = RoutedQuestion(Route.SPEAKER_SPECIFIC, "Bob", "What did Bob say about QA?")
    service, retriever, router, meeting_id = await setup(routed=routed)

    prepared = await service.prepare("And Bob?", None, [meeting_id])

    assert router.calls == [("And Bob?", [], ["Bob", "Marco", "Priya"])]
    question, filters = retriever.searches[0]
    assert question == "What did Bob say about QA?"
    assert filters is not None
    assert (filters.meeting_ids, filters.speakers) == ((meeting_id,), ("Bob",))
    assert prepared.routed == routed


async def test_no_speaker_means_no_speaker_filter() -> None:
    service, retriever, _, _ = await setup()

    await service.prepare("When?")

    _, filters = retriever.searches[0]
    assert filters is not None and filters.speakers == ()


# --- answer -------------------------------------------------------------------------------------


async def test_answer_streams_meta_tokens_then_valid_citations_and_done() -> None:
    llm = FakeLLMClient(text_pieces=["Monday ", "[S3], not Friday [S1]", " [S9]."])
    service, _, _, _ = await setup(llm=llm)
    prepared = await service.prepare("When do we ship?")

    sent = await events(service, prepared)

    assert isinstance(sent[0], Meta)
    assert [e.text for e in sent if isinstance(e, Token)] == [
        "Monday ",
        "[S3], not Friday [S1]",
        " [S9].",
    ]
    citations = next(e for e in sent if isinstance(e, Citations)).citations
    assert [(c.label, c.seq, c.speaker) for c in citations] == [
        ("S3", 2, "Priya"),
        ("S1", 0, "Priya"),
    ]
    assert isinstance(sent[-1], Done)
    assert sent[-1].answered


async def test_answer_without_valid_citations_is_not_answered() -> None:
    service, _, _, _ = await setup(llm=FakeLLMClient(text_pieces=[NOT_COVERED_ANSWER]))
    prepared = await service.prepare("What about pricing?")

    sent = await events(service, prepared)

    assert sent[-2] == Citations(())
    assert isinstance(sent[-1], Done)
    assert not sent[-1].answered


async def test_nothing_found_answers_not_covered_without_calling_the_model() -> None:
    llm = FakeLLMClient()
    service, _, _, _ = await setup(hits_for=[], llm=llm)
    prepared = await service.prepare("Who owns pricing?")

    sent = await events(service, prepared)

    assert [e for e in sent if isinstance(e, Token)] == [Token(NOT_COVERED_ANSWER)]
    assert isinstance(sent[-1], Done)
    assert not sent[-1].answered
    assert all(kind != "text" for kind, _, _ in llm.calls)


async def test_answer_prompt_has_the_labelled_lines_and_the_rewritten_question() -> None:
    llm = FakeLLMClient()
    routed = RoutedQuestion(Route.FACTUAL_QA, None, "When does the beta ship?")
    service, _, _, _ = await setup(routed=routed, llm=llm)
    prepared = await service.prepare("When?")

    await events(service, prepared)

    _, _, messages = llm.calls[-1]
    assert "[S1] 00:00:01 Priya: Let's ship the beta on Friday." in messages[-1].text
    assert "When does the beta ship?" in messages[-1].text


async def test_model_failure_reaches_the_caller() -> None:
    service, _, _, _ = await setup(llm=FakeLLMClient(fail=True))
    prepared = await service.prepare("When?")

    with pytest.raises(DependencyUnavailableError):
        await events(service, prepared)


# --- memory -------------------------------------------------------------------------------------


async def test_a_new_conversation_is_saved_once_the_answer_is_complete() -> None:
    conversations = FakeConversationRepository()
    llm = FakeLLMClient(text_pieces=["Monday [S3]."])
    service, _, _, meeting_id = await setup(llm=llm, conversations=conversations)
    prepared = await service.prepare("When do we ship?", None, [meeting_id])

    sent = await events(service, prepared)

    meta = sent[0]
    assert isinstance(meta, Meta) and meta.history_used == 0
    detail = await conversations.detail(meta.conversation_id)
    assert detail is not None
    assert detail.conversation.title == "When do we ship?"
    assert detail.conversation.scope_meeting_ids == (meeting_id,)
    user, assistant = detail.messages
    assert (user.role, user.text) == (Role.USER, "When do we ship?")
    assert (assistant.text, assistant.answered) == ("Monday [S3].", True)
    assert [c.label for c in assistant.citations] == ["S3"]


async def test_a_follow_up_sees_recent_messages_and_keeps_the_scope() -> None:
    conversations = FakeConversationRepository()
    service, retriever, router, meeting_id = await setup(conversations=conversations)
    first = await service.prepare("When do we ship?", None, [meeting_id])
    await events(service, first)

    follow_up = await service.prepare("And who disagreed?", first.conversation_id)
    sent = await events(service, follow_up)

    _, history, _ = router.calls[-1]
    assert history == [
        ChatMessage(Role.USER, "When do we ship?"),
        ChatMessage(Role.ASSISTANT, "An answer."),
    ]
    meta = sent[0]
    assert isinstance(meta, Meta) and meta.history_used == 2
    _, filters = retriever.searches[-1]
    assert filters is not None and filters.meeting_ids == (meeting_id,)
    detail = await conversations.detail(first.conversation_id)
    assert detail is not None and len(detail.messages) == 4


async def test_an_unknown_conversation_is_rejected() -> None:
    service, _, _, _ = await setup()

    with pytest.raises(ConversationNotFoundError):
        await service.prepare("Hi?", UUID(int=42))


async def test_nothing_is_saved_when_the_model_fails() -> None:
    conversations = FakeConversationRepository()
    service, _, _, _ = await setup(llm=FakeLLMClient(fail=True), conversations=conversations)
    prepared = await service.prepare("When?")

    with pytest.raises(DependencyUnavailableError):
        await events(service, prepared)
    assert conversations.conversations == {}


# --- prepare: stored outcomes (ADR 0006) ---------------------------------------------------------

OUTCOMES = MeetingSummary(
    "Ship Monday.",
    (),
    decisions=(NewDecision("Ship on Monday", ("Priya", "Bob"), (2,), 15.0),),
    action_items=(
        NewActionItem("Finish QA", "Bob", "Monday", (1,), 9.0),
        NewActionItem("Look into SSO", "Marco", None, (3,), 20.0),
    ),
)


async def outcome_setup(
    route: Route, speaker: str | None = None, save: bool = True
) -> tuple[ChatService, FakeRetriever]:
    repository = FakeMeetingRepository()
    meeting_id = await ready_meeting(repository)
    if save:
        await repository.save_summary(meeting_id, OUTCOMES, "summary_v2")
    retriever = FakeRetriever([hit(meeting_id, 0, 0)])
    conversations = FakeConversationRepository()
    uow = FakeUnitOfWork(repository, conversations=conversations)
    router = FakeRouter(RoutedQuestion(route, speaker, "question"))
    service = ChatService(
        repository, conversations, retriever, router, FakeLLMClient(), lambda: uow
    )
    return service, retriever


async def test_action_item_questions_get_every_stored_item_plus_the_search_hits() -> None:
    service, retriever = await outcome_setup(Route.ACTION_ITEMS)

    prepared = await service.prepare("What are the action items?")

    assert len(retriever.searches) == 1
    assert [(line.label, line.seq, line.speaker) for line in prepared.lines] == [
        ("S1", 0, "Priya"),  # the search hit, merged in transcript order
        ("S2", 1, "Bob"),
        ("S3", 3, "Marco"),
    ]


async def test_a_person_limits_action_items_to_their_own() -> None:
    service, _ = await outcome_setup(Route.ACTION_ITEMS, speaker="Marco")

    prepared = await service.prepare("What does Marco have to do?")

    assert [line.seq for line in prepared.lines] == [0, 3]  # Bob's item is not included


async def test_decision_questions_get_the_lines_of_stored_decisions() -> None:
    service, retriever = await outcome_setup(Route.DECISIONS, speaker="Bob")

    prepared = await service.prepare("What did Bob agree to?")

    assert len(retriever.searches) == 1
    assert [line.seq for line in prepared.lines] == [0, 2]


async def test_without_stored_outcomes_the_question_falls_back_to_search() -> None:
    service, retriever = await outcome_setup(Route.ACTION_ITEMS, save=False)

    prepared = await service.prepare("What are the action items?")

    assert len(retriever.searches) == 1
    assert [line.seq for line in prepared.lines] == [0]


async def test_other_routes_still_use_search() -> None:
    service, retriever = await outcome_setup(Route.FACTUAL_QA)

    await service.prepare("Why the delay?")

    assert len(retriever.searches) == 1


def test_merged_lines_keep_each_line_once_in_transcript_order_and_relabel() -> None:
    first, second = uuid_for(1, 1), uuid_for(2, 2)

    def line(meeting_id: UUID, seq: int) -> ContextLine:
        return ContextLine("old", meeting_id, str(meeting_id), seq, "Priya", float(seq), "text")

    merged = merge_lines([line(first, 5), line(first, 2)], [line(second, 1), line(first, 2)])

    assert [(m.label, m.meeting_id, m.seq) for m in merged] == [
        ("S1", first, 2),
        ("S2", first, 5),
        ("S3", second, 1),
    ]


# --- query traces --------------------------------------------------------------------------------


def ticking(*readings: float) -> Callable[[], float]:
    """A clock that returns the given readings in order (seconds)."""
    values = iter(readings)
    return lambda: next(values)


async def test_every_answer_saves_a_trace_with_its_id_in_done() -> None:
    repository = FakeMeetingRepository()
    meeting_id = await ready_meeting(repository)
    conversations, traces = FakeConversationRepository(), FakeTraceRepository()
    uow = FakeUnitOfWork(repository, conversations=conversations, traces=traces)
    service = ChatService(
        repository,
        conversations,
        FakeRetriever([hit(meeting_id, 0, 1)]),
        FakeRouter(RoutedQuestion(Route.SPEAKER_SPECIFIC, "Bob", "What did Bob say?")),
        FakeLLMClient(text_pieces=["Two more days [S2] [S7]."]),
        lambda: uow,
        clock=ticking(0.0, 0.2, 0.25, 0.3, 1.3),
    )

    sent = await events(service, await service.prepare("And Bob?"))

    [trace] = traces.traces
    done = sent[-1]
    assert isinstance(done, Done)
    assert done.trace_id == trace.id
    assert trace.message_id == conversations.exchanges[-1].answer_id
    assert (trace.route, trace.speaker, trace.standalone_question) == (
        Route.SPEAKER_SPECIFIC,
        "Bob",
        "What did Bob say?",
    )
    assert [(r.chunk_id, r.meeting_id) for r in trace.retrieved] == [(uuid_for(0, 1), meeting_id)]
    assert (trace.outcome_lines, trace.context_lines) == (0, 2)
    assert trace.answer_model == "fake-llm"
    assert trace.latency_ms == {"route": 200, "retrieve": 50, "generate": 1000, "total": 1300}
    assert (trace.answered, trace.citations, trace.invalid_citations) == (
        True,
        1,
        1,
    )  # [S7] unknown


async def test_a_trace_records_that_no_model_was_called_when_nothing_was_found() -> None:
    repository = FakeMeetingRepository()
    await ready_meeting(repository)
    conversations, traces = FakeConversationRepository(), FakeTraceRepository()
    uow = FakeUnitOfWork(repository, conversations=conversations, traces=traces)
    service = ChatService(
        repository, conversations, FakeRetriever([]), FakeRouter(None), FakeLLMClient(), lambda: uow
    )

    await events(service, await service.prepare("Pricing?"))

    [trace] = traces.traces
    assert (trace.answer_model, trace.answered, trace.retrieved) == (None, False, ())
