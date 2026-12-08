from collections.abc import Sequence
from datetime import date
from uuid import UUID

import pytest

from app.ai.answering import NOT_COVERED_ANSWER
from app.domain.chat import ChatMessage, Role
from app.domain.chunk import ChunkHit
from app.domain.errors import DependencyUnavailableError
from app.domain.meeting import MeetingStatus, NewMeeting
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
)
from tests.fakes import FakeLLMClient, FakeMeetingRepository, FakeRetriever, FakeRouter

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
) -> tuple[ChatService, FakeRetriever, FakeRouter, UUID]:
    repository = FakeMeetingRepository()
    meeting_id = await ready_meeting(repository)
    retriever = FakeRetriever([hit(meeting_id, a, b) for a, b in hits_for])
    router = FakeRouter(routed)
    service = ChatService(repository, retriever, router, llm or FakeLLMClient())
    return service, retriever, router, meeting_id


# --- prepare ------------------------------------------------------------------------------------


async def test_overlapping_chunks_become_unique_labelled_lines_in_order() -> None:
    service, _, _, meeting_id = await setup(hits_for=[(1, 2), (0, 1)])

    prepared = await service.prepare("When do we ship?", [])

    assert [(line.label, line.seq, line.speaker) for line in prepared.lines] == [
        ("S1", 0, "Priya"),
        ("S2", 1, "Bob"),  # in both chunks, kept once
        ("S3", 2, "Priya"),
    ]
    assert prepared.lines[0].meeting_id == meeting_id


async def test_router_gets_history_and_speakers_and_search_uses_its_output() -> None:
    routed = RoutedQuestion(Route.SPEAKER_SPECIFIC, "Bob", "What did Bob say about QA?")
    service, retriever, router, meeting_id = await setup(routed=routed)
    history = [ChatMessage(Role.USER, "What about QA?")]

    prepared = await service.prepare("And Bob?", history, [meeting_id])

    assert router.calls == [("And Bob?", history, ["Bob", "Marco", "Priya"])]
    question, filters = retriever.searches[0]
    assert question == "What did Bob say about QA?"
    assert filters is not None
    assert (filters.meeting_ids, filters.speakers) == ((meeting_id,), ("Bob",))
    assert prepared.routed == routed


async def test_no_speaker_means_no_speaker_filter() -> None:
    service, retriever, _, _ = await setup()

    await service.prepare("When?", [])

    _, filters = retriever.searches[0]
    assert filters is not None and filters.speakers == ()


# --- answer -------------------------------------------------------------------------------------


async def test_answer_streams_meta_tokens_then_valid_citations_and_done() -> None:
    llm = FakeLLMClient(text_pieces=["Monday ", "[S3], not Friday [S1]", " [S9]."])
    service, _, _, _ = await setup(llm=llm)
    prepared = await service.prepare("When do we ship?", [])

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
    assert sent[-1] == Done(answered=True)


async def test_answer_without_valid_citations_is_not_answered() -> None:
    service, _, _, _ = await setup(llm=FakeLLMClient(text_pieces=[NOT_COVERED_ANSWER]))
    prepared = await service.prepare("What about pricing?", [])

    sent = await events(service, prepared)

    assert sent[-2] == Citations(())
    assert sent[-1] == Done(answered=False)


async def test_nothing_found_answers_not_covered_without_calling_the_model() -> None:
    llm = FakeLLMClient()
    service, _, _, _ = await setup(hits_for=[], llm=llm)
    prepared = await service.prepare("Who owns pricing?", [])

    sent = await events(service, prepared)

    assert [e for e in sent if isinstance(e, Token)] == [Token(NOT_COVERED_ANSWER)]
    assert sent[-1] == Done(answered=False)
    assert all(kind != "text" for kind, _, _ in llm.calls)


async def test_answer_prompt_has_the_labelled_lines_and_the_rewritten_question() -> None:
    llm = FakeLLMClient()
    routed = RoutedQuestion(Route.FACTUAL_QA, None, "When does the beta ship?")
    service, _, _, _ = await setup(routed=routed, llm=llm)
    prepared = await service.prepare("When?", [])

    await events(service, prepared)

    _, _, messages = llm.calls[-1]
    assert "[S1] 00:00:01 Priya: Let's ship the beta on Friday." in messages[-1].text
    assert "When does the beta ship?" in messages[-1].text


async def test_model_failure_reaches_the_caller() -> None:
    service, _, _, _ = await setup(llm=FakeLLMClient(fail=True))
    prepared = await service.prepare("When?", [])

    with pytest.raises(DependencyUnavailableError):
        await events(service, prepared)
