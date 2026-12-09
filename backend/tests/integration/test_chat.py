"""Ask a question end to end on real Postgres: upload -> index -> route -> hybrid search ->
answer -> citations. Only the models are fakes, so nothing is called over the network.
"""

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.ai.prompts import load_prompt
from app.ai.router import PROMPT as ROUTER_PROMPT
from app.config import Settings
from app.db.meeting_repository import SqlMeetingRepository
from app.db.models import QueryTraceRow
from app.domain.meeting import MeetingStatus, NewMeeting
from app.ingestion.txt_parser import parse_txt
from app.main import create_app
from tests.fakes import FakeEmbedder, FakeLLMClient

pytestmark = pytest.mark.anyio

SAMPLE = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "sample-transcripts"
    / "2026-11-30-beta-launch-sync.txt"
)


def parse_sse(text: str) -> list[tuple[str, Any]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        events.append((fields["event"], json.loads(fields["data"])))
    return events


async def stored_trace(database_url: str, trace_id: UUID) -> QueryTraceRow | None:
    engine = create_async_engine(database_url)
    try:
        async with AsyncSession(engine) as session:
            return await session.get(QueryTraceRow, trace_id)
    finally:
        await engine.dispose()


def test_question_is_answered_with_citations_to_real_transcript_lines(database_url: str) -> None:
    llm = FakeLLMClient(
        json_reply={"route": "factual_qa", "speaker": None, "standalone_question": "x"},
        text_pieces=["The beta is discussed here [S1]", " and here [S2]. Also [S99]."],
    )
    app = create_app(Settings(app_env="test", database_url=database_url), FakeEmbedder(), llm)

    with TestClient(app) as client:
        upload = client.post(
            "/api/v1/meetings", files={"file": (SAMPLE.name, SAMPLE.read_bytes(), "text/plain")}
        )
        assert upload.status_code == 202
        response = client.post("/api/v1/chat", json={"question": "When does the beta ship?"})

    assert response.status_code == 200
    events = dict(parse_sse(response.text))
    citations = events["citations"]["citations"]
    assert [c["label"] for c in citations] == ["S1", "S2"]  # the invented S99 is dropped
    for citation in citations:
        assert citation["meeting_title"] == SAMPLE.stem
        assert citation["speaker"] and citation["quote"]
    assert events["done"]["answered"] is True
    trace = asyncio.run(stored_trace(database_url, UUID(events["done"]["trace_id"])))
    assert trace is not None  # every answer is saved with its query trace
    assert (trace.route, trace.answered, trace.citations, trace.invalid_citations) == (
        "factual_qa",
        True,
        2,
        1,  # S99
    )
    assert trace.models == {"answer": "fake-llm"}
    assert set(trace.latency_ms) == {"route", "retrieve", "generate", "total"}

    _, _, messages = llm.calls[-1]
    assert "[S1]" in messages[-1].text  # the model saw labelled transcript lines
    assert "When does the beta ship?" in messages[-1].text  # first question: never rewritten


def test_router_only_sees_speakers_of_ready_meetings(database_url: str) -> None:
    llm = FakeLLMClient(json_reply={}, text_pieces=["-"])
    app = create_app(Settings(app_env="test", database_url=database_url), FakeEmbedder(), llm)

    with TestClient(app) as client:
        client.post(
            "/api/v1/meetings", files={"file": (SAMPLE.name, SAMPLE.read_bytes(), "text/plain")}
        )
        client.post("/api/v1/chat", json={"question": "Who spoke?"})

    # The upload's background summary also calls the model; pick the router's call by its prompt
    router_prompt = load_prompt(ROUTER_PROMPT)
    _, _, router_messages = next(call for call in llm.calls if call[1] == router_prompt)
    speakers_line = router_messages[0].text.splitlines()[0]
    assert speakers_line.startswith("Known speakers: ")
    assert speakers_line != "Known speakers: (unknown)"


async def test_utterances_between_and_speaker_names(session: AsyncSession) -> None:
    repository = SqlMeetingRepository(session)
    transcript = parse_txt(
        "[00:00:01] Priya: One.\n[00:00:02] Bob: Two.\n[00:00:03] Marco: Three.\n"
    )
    ready = await repository.add(NewMeeting("Ready", date(2026, 12, 1), "a.txt", transcript))
    await repository.set_status(ready.id, MeetingStatus.READY)
    other = parse_txt("[00:00:01] Zed: Not indexed yet.\n")
    processing = await repository.add(NewMeeting("Busy", None, "b.txt", other))
    await session.commit()

    middle = await repository.utterances_between(ready.id, 1, 2)

    assert [(u.seq, u.speaker) for u in middle] == [(1, "Bob"), (2, "Marco")]
    assert await repository.speaker_names() == ("Bob", "Marco", "Priya")  # Zed: not ready
    assert await repository.speaker_names([processing.id]) == ()


def test_conversations_are_remembered_and_continued(database_url: str) -> None:
    llm = FakeLLMClient(
        json_reply={"route": "factual_qa", "speaker": None, "standalone_question": "x"},
        text_pieces=["The beta is discussed here [S1]."],
    )
    app = create_app(Settings(app_env="test", database_url=database_url), FakeEmbedder(), llm)

    with TestClient(app) as client:
        client.post(
            "/api/v1/meetings", files={"file": (SAMPLE.name, SAMPLE.read_bytes(), "text/plain")}
        )
        first = dict(parse_sse(client.post("/api/v1/chat", json={"question": "Beta?"}).text))
        conversation_id = first["meta"]["conversation_id"]
        follow_up = dict(
            parse_sse(
                client.post(
                    "/api/v1/chat",
                    json={"question": "And QA?", "conversation_id": conversation_id},
                ).text
            )
        )
        listed = client.get("/api/v1/conversations").json()["items"]
        detail = client.get(f"/api/v1/conversations/{conversation_id}").json()

    assert follow_up["meta"]["history_used"] == 2  # short-term memory: the first exchange
    assert [c["id"] for c in listed] == [conversation_id]
    assert listed[0]["message_count"] == 4
    assert [m["text"] for m in detail["messages"] if m["role"] == "user"] == ["Beta?", "And QA?"]
    assert detail["messages"][1]["citations"][0]["label"] == "S1"
