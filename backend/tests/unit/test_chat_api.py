"""POST /api/v1/chat over HTTP: request validation and the SSE wire format."""

import asyncio
import json
from datetime import date
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_chat_service
from app.config import Settings
from app.domain.chunk import ChunkHit
from app.domain.meeting import MeetingStatus, NewMeeting
from app.ingestion.txt_parser import parse_txt
from app.main import create_app
from app.services.chat import ChatService
from tests.fakes import (
    FakeConversationRepository,
    FakeEmbedder,
    FakeLLMClient,
    FakeMeetingRepository,
    FakeRetriever,
    FakeRouter,
    FakeUnitOfWork,
)

URL = "/api/v1/chat"
TRANSCRIPT = "[00:00:01] Priya: Let's ship on Friday.\n[00:00:09] Bob: QA needs two more days.\n"


def client_for(llm: FakeLLMClient, found: bool = True) -> TestClient:
    repository = FakeMeetingRepository()
    meeting = asyncio.run(
        repository.add(NewMeeting("Beta sync", date(2026, 11, 30), "b.txt", parse_txt(TRANSCRIPT)))
    )
    asyncio.run(repository.set_status(meeting.id, MeetingStatus.READY))
    hits = [ChunkHit(meeting.id, meeting.id, "Beta sync", None, 0, 1, (), 0, 9, "", 1)]
    conversations = FakeConversationRepository()
    uow = FakeUnitOfWork(repository, conversations=conversations)
    service = ChatService(
        repository,
        uow.outcomes,
        conversations,
        FakeRetriever(hits if found else []),
        FakeRouter(),
        llm,
        lambda: uow,
    )

    app = create_app(Settings(app_env="test"), FakeEmbedder(), llm)
    app.dependency_overrides[get_chat_service] = lambda: service
    return TestClient(app)


def parse_sse(text: str) -> list[tuple[str, Any]]:
    """[(event name, decoded JSON data), ...] from an SSE body."""
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_answer_is_streamed_as_sse_events_in_order() -> None:
    llm = FakeLLMClient(text_pieces=["Friday ", "[S1]."])

    response = client_for(llm).post(URL, json={"question": "When do we ship?"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["meta", "token", "token", "citations", "done"]
    meta = events[0][1]
    assert UUID(meta.pop("conversation_id"))
    assert meta == {
        "route": "factual_qa",
        "filters": {"speaker": None},
        "standalone_question": "When do we ship?",
        "history_used": 0,
    }
    citation = events[3][1]["citations"][0]
    assert citation["label"] == "S1"
    assert (citation["speaker"], citation["seq"], citation["start_s"]) == ("Priya", 0, 1.0)
    assert citation["quote"] == "Let's ship on Friday."
    done = events[4][1]
    assert UUID(done.pop("trace_id"))
    assert done == {"answered": True}


def test_nothing_found_is_a_not_answered_stream() -> None:
    response = client_for(FakeLLMClient(), found=False).post(URL, json={"question": "Pricing?"})

    events = parse_sse(response.text)
    assert events[-2] == ("citations", {"citations": []})
    name, done = events[-1]
    assert (name, done["answered"]) == ("done", False)


def test_model_failure_mid_stream_becomes_an_error_event(
    caplog: pytest.LogCaptureFixture,
) -> None:
    response = client_for(FakeLLMClient(fail=True)).post(URL, json={"question": "When?"})

    events = parse_sse(response.text)
    assert events[0][0] == "meta"
    name, problem = events[-1]
    assert name == "error"
    assert problem["status"] == 503
    assert problem["title"]
    assert "Chat stream ended with an error: Dependency unavailable: llm" in caplog.text


def test_a_follow_up_continues_the_conversation_from_meta() -> None:
    client = client_for(FakeLLMClient())
    first = parse_sse(client.post(URL, json={"question": "When do we ship?"}).text)
    conversation_id = first[0][1]["conversation_id"]

    response = client.post(URL, json={"question": "And Bob?", "conversation_id": conversation_id})

    meta = parse_sse(response.text)[0][1]
    assert meta["conversation_id"] == conversation_id
    assert meta["history_used"] == 2


def test_an_unknown_conversation_is_a_404_before_streaming() -> None:
    body = {"question": "Hi?", "conversation_id": "3f1c0000-0000-0000-0000-000000000000"}

    response = client_for(FakeLLMClient()).post(URL, json=body)

    assert response.status_code == 404
    assert response.json()["title"] == "Conversation not found"


def test_invalid_requests_are_rejected_before_any_model_call() -> None:
    llm = FakeLLMClient()
    client = client_for(llm)
    bad_bodies: list[dict[str, Any]] = [
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 1001},
        {"question": "Q?", "conversation_id": "not-a-uuid"},
        {"question": "Q?", "meeting_ids": ["3f1c0000-0000-0000-0000-000000000000"] * 101},
        {"question": "Q?", "meeting_ids": ["not-a-uuid"]},
        {},
    ]

    for body in bad_bodies:
        assert client.post(URL, json=body).status_code == 422, body
    assert llm.calls == []
