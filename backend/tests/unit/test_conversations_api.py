"""GET/DELETE /api/v1/conversations over HTTP, with an in-memory repository."""

import asyncio
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_conversation_service
from app.config import Settings
from app.domain.answer import Citation
from app.domain.conversation import Exchange
from app.main import create_app
from app.services.conversations import ConversationService
from tests.fakes import FakeConversationRepository, FakeEmbedder, FakeLLMClient

URL = "/api/v1/conversations"
MEETING = UUID(int=7)


def client_with_one_conversation() -> tuple[TestClient, UUID]:
    conversations = FakeConversationRepository()
    cid = uuid4()
    citation = Citation("S1", MEETING, "Beta sync", 4, "Bob", 65.0, "QA needs two days.")
    asyncio.run(
        conversations.save_exchange(
            Exchange(cid, True, (MEETING,), "Who raised QA?", "Bob [S1].", (citation,), True)
        )
    )
    app = create_app(Settings(app_env="test"), FakeEmbedder(), FakeLLMClient())
    app.dependency_overrides[get_conversation_service] = lambda: ConversationService(conversations)
    return TestClient(app), cid


def test_lists_conversations_with_their_message_count() -> None:
    client, cid = client_with_one_conversation()

    body = client.get(URL).json()

    assert body["next_cursor"] is None
    [item] = body["items"]
    assert item["id"] == str(cid)
    assert (item["title"], item["message_count"]) == ("Who raised QA?", 2)
    assert item["scope_meeting_ids"] == [str(MEETING)]


def test_a_conversation_has_its_messages_and_citations_in_order() -> None:
    client, cid = client_with_one_conversation()

    body = client.get(f"{URL}/{cid}").json()

    question, answer = body["messages"]
    assert (question["role"], question["text"], question["citations"]) == (
        "user",
        "Who raised QA?",
        [],
    )
    assert (answer["role"], answer["answered"]) == ("assistant", True)
    assert answer["citations"][0]["speaker"] == "Bob"
    assert answer["citations"][0]["seq"] == 4


def test_deleting_forgets_the_conversation() -> None:
    client, cid = client_with_one_conversation()

    assert client.delete(f"{URL}/{cid}").status_code == 204
    assert client.get(f"{URL}/{cid}").status_code == 404
    assert client.delete(f"{URL}/{cid}").status_code == 404


def test_unknown_conversation_is_a_problem_response() -> None:
    client, _ = client_with_one_conversation()

    response = client.get(f"{URL}/{uuid4()}")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


def test_lists_only_the_chats_about_one_meeting() -> None:
    client, cid = client_with_one_conversation()

    about = client.get(URL, params={"meeting_id": str(MEETING)}).json()["items"]
    other = client.get(URL, params={"meeting_id": str(UUID(int=8))}).json()["items"]

    assert [item["id"] for item in about] == [str(cid)]
    assert other == []
