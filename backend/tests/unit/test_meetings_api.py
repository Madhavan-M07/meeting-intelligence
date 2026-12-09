import asyncio
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.deps import (
    get_conversation_repository,
    get_meeting_processor,
    get_meeting_repository,
    get_outcome_repository,
)
from app.config import Settings
from app.domain.conversation import Exchange
from app.domain.meeting import MeetingStatus, SummaryStatus
from app.domain.outcomes import NewActionItem, NewDecision
from app.main import create_app
from tests.fakes import (
    FakeConversationRepository,
    FakeEmbedder,
    FakeMeetingRepository,
    FakeOutcomeRepository,
    FakeProcessor,
)

VALID = b"[00:00:01] Priya: Let's ship on Friday.\n[00:00:09] Bob: QA needs two more days.\n"
URL = "/api/v1/meetings"


def client_with(
    repository: FakeMeetingRepository,
    max_upload_bytes: int = 1024,
    processor: FakeProcessor | None = None,
    outcomes: FakeOutcomeRepository | None = None,
    conversations: FakeConversationRepository | None = None,
) -> TestClient:
    app = create_app(Settings(app_env="test", max_upload_bytes=max_upload_bytes), FakeEmbedder())
    app.dependency_overrides[get_meeting_repository] = lambda: repository
    outcome_repository = outcomes or FakeOutcomeRepository(repository)
    app.dependency_overrides[get_outcome_repository] = lambda: outcome_repository
    conversation_repository = conversations or FakeConversationRepository()
    app.dependency_overrides[get_conversation_repository] = lambda: conversation_repository
    app.dependency_overrides[get_meeting_processor] = lambda: processor or FakeProcessor()
    return TestClient(app)


def test_upload_returns_202_with_meeting_summary_and_location() -> None:
    repository = FakeMeetingRepository()

    response = client_with(repository).post(
        URL,
        files={"file": ("beta-sync.txt", VALID, "text/plain")},
        data={"title": "Beta sync", "meeting_date": "2026-11-30"},
    )

    assert response.status_code == 202
    body = response.json()
    assert body["title"] == "Beta sync"
    assert body["status"] == "processing"
    assert body["utterance_count"] == 2
    assert body["speakers"] == ["Priya", "Bob"]
    assert body["duration_s"] == 9.0
    assert response.headers["location"] == f"{URL}/{body['id']}"
    assert len(repository.added) == 1


def test_upload_schedules_background_processing() -> None:
    processor = FakeProcessor()
    client = client_with(FakeMeetingRepository(), processor=processor)

    body = client.post(URL, files={"file": ("a.txt", VALID, "text/plain")}).json()

    assert [str(i) for i in processor.processed] == [body["id"]]


def test_rejected_upload_schedules_nothing() -> None:
    processor = FakeProcessor()
    client = client_with(FakeMeetingRepository(), processor=processor)

    client.post(URL, files={"file": ("a.pdf", VALID, "application/pdf")})

    assert processor.processed == []


def test_broken_transcript_returns_422_with_line_numbers() -> None:
    response = client_with(FakeMeetingRepository()).post(
        URL, files={"file": ("bad.txt", b"[00:00:05] A: hi\n[00:00:01] B: back", "text/plain")}
    )

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["errors"] == [{"line": 2, "reason": "timestamp goes backwards"}]


def test_wrong_file_type_returns_415() -> None:
    response = client_with(FakeMeetingRepository()).post(
        URL, files={"file": ("notes.pdf", VALID, "application/pdf")}
    )

    assert response.status_code == 415


def test_too_large_file_returns_413_and_stores_nothing() -> None:
    repository = FakeMeetingRepository()

    response = client_with(repository, max_upload_bytes=10).post(
        URL, files={"file": ("big.txt", VALID, "text/plain")}
    )

    assert response.status_code == 413
    assert repository.added == []


def test_missing_file_is_rejected() -> None:
    response = client_with(FakeMeetingRepository()).post(URL, data={"title": "no file"})

    assert response.status_code == 422


def upload(client: TestClient, filename: str, title: str) -> None:
    response = client.post(
        URL, files={"file": (filename, VALID, "text/plain")}, data={"title": title}
    )
    assert response.status_code == 202


def test_list_returns_uploaded_meetings_with_speakers() -> None:
    client = client_with(FakeMeetingRepository())
    upload(client, "a.txt", "Beta sync")

    response = client.get(URL)

    assert response.status_code == 200
    body = response.json()
    assert body["next_cursor"] is None
    [item] = body["items"]
    assert item["title"] == "Beta sync"
    assert item["status"] == "processing"
    assert item["speakers"] == ["Priya", "Bob"]
    assert item["error"] is None


def test_list_filters_by_title() -> None:
    client = client_with(FakeMeetingRepository())
    upload(client, "a.txt", "Beta sync")
    upload(client, "b.txt", "Q1 planning")

    response = client.get(URL, params={"q": "  q1 "})

    assert [m["title"] for m in response.json()["items"]] == ["Q1 planning"]


def test_list_rejects_limit_outside_1_to_200() -> None:
    client = client_with(FakeMeetingRepository())

    assert client.get(URL, params={"limit": 0}).status_code == 422
    assert client.get(URL, params={"limit": 201}).status_code == 422


def test_get_meeting_returns_detail_with_talk_time() -> None:
    client = client_with(FakeMeetingRepository())
    created = client.post(URL, files={"file": ("a.txt", VALID, "text/plain")}).json()

    response = client.get(f"{URL}/{created['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "a"
    assert body["source_filename"] == "a.txt"
    assert body["status"] == "processing"
    assert body["summary"] is None
    assert body["summary_status"] == "pending"
    assert body["topics"] == []
    # Priya speaks 00:01-00:09; Bob's line is the last one, so it has no end time
    assert body["speakers"] == [
        {"name": "Priya", "talk_time_s": 8.0, "talk_time_pct": 100.0, "utterance_count": 1},
        {"name": "Bob", "talk_time_s": 0.0, "talk_time_pct": 0.0, "utterance_count": 1},
    ]


def test_get_unknown_meeting_returns_404_problem() -> None:
    response = client_with(FakeMeetingRepository()).get(
        f"{URL}/00000000-0000-0000-0000-000000000000"
    )

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["title"] == "Meeting not found"


def test_get_meeting_with_malformed_id_is_rejected() -> None:
    assert client_with(FakeMeetingRepository()).get(f"{URL}/not-a-uuid").status_code == 422


THREE_LINES = (
    b"[00:00:01] Priya: Ship on Friday.\n"
    b"[00:00:05] Bob: QA needs two more days.\n"
    b"[00:00:09] Priya: Then Tuesday, QA first.\n"
)


def upload_three_lines(client: TestClient) -> str:
    response = client.post(URL, files={"file": ("a.txt", THREE_LINES, "text/plain")})
    return str(response.json()["id"])


def test_utterances_are_paged_in_order() -> None:
    client = client_with(FakeMeetingRepository())
    meeting_id = upload_three_lines(client)

    first = client.get(f"{URL}/{meeting_id}/utterances", params={"limit": 2}).json()
    rest = client.get(
        f"{URL}/{meeting_id}/utterances", params={"limit": 2, "from_seq": first["next_cursor"]}
    ).json()

    assert [u["seq"] for u in first["items"]] == [0, 1]
    assert first["next_cursor"] == "2"
    assert first["items"][0] == {
        "seq": 0,
        "speaker": "Priya",
        "start_s": 1.0,
        "end_s": 5.0,
        "text": "Ship on Friday.",
    }
    assert [u["seq"] for u in rest["items"]] == [2]
    assert rest["next_cursor"] is None


def test_utterances_can_be_searched() -> None:
    client = client_with(FakeMeetingRepository())
    meeting_id = upload_three_lines(client)

    body = client.get(f"{URL}/{meeting_id}/utterances", params={"q": " qa "}).json()

    assert [u["seq"] for u in body["items"]] == [1, 2]


def test_utterances_of_unknown_meeting_return_404() -> None:
    response = client_with(FakeMeetingRepository()).get(
        f"{URL}/00000000-0000-0000-0000-000000000000/utterances"
    )

    assert response.status_code == 404


def ready_meeting(repository: FakeMeetingRepository, summary: SummaryStatus) -> str:
    """Upload a meeting, then mark it ready with the given summary status."""
    client = client_with(repository)
    meeting_id = UUID(client.post(URL, files={"file": ("a.txt", VALID, "text/plain")}).json()["id"])
    asyncio.run(repository.set_status(meeting_id, MeetingStatus.READY))
    asyncio.run(repository.set_summary_status(meeting_id, summary))
    return str(meeting_id)


def test_a_failed_summary_can_be_written_again() -> None:
    repository = FakeMeetingRepository()
    meeting_id = ready_meeting(repository, SummaryStatus.FAILED)
    processor = FakeProcessor()

    response = client_with(repository, processor=processor).post(f"{URL}/{meeting_id}/summary")

    assert response.status_code == 202
    assert response.json()["summary_status"] == "pending"
    assert [str(i) for i in processor.summarized] == [meeting_id]


def test_a_summary_being_written_is_not_started_twice() -> None:
    repository = FakeMeetingRepository()
    meeting_id = ready_meeting(repository, SummaryStatus.PENDING)
    processor = FakeProcessor()

    response = client_with(repository, processor=processor).post(f"{URL}/{meeting_id}/summary")

    assert response.status_code == 202
    assert processor.summarized == []


def test_a_meeting_still_processing_cannot_be_summarised_yet() -> None:
    repository = FakeMeetingRepository()
    client = client_with(repository)
    created = client.post(URL, files={"file": ("a.txt", VALID, "text/plain")}).json()

    response = client.post(f"{URL}/{created['id']}/summary")

    assert response.status_code == 409
    assert response.json()["title"] == "Meeting is not ready"


def test_summary_of_unknown_meeting_returns_404() -> None:
    response = client_with(FakeMeetingRepository()).post(
        f"{URL}/00000000-0000-0000-0000-000000000000/summary"
    )

    assert response.status_code == 404


def test_the_list_shows_each_summary_and_its_status() -> None:
    repository = FakeMeetingRepository()
    ready_meeting(repository, SummaryStatus.FAILED)

    [item] = client_with(repository).get(URL).json()["items"]

    assert item["summary"] is None
    assert item["summary_status"] == "failed"
    assert item["conversation_count"] == 0


def test_meeting_detail_includes_decisions_and_action_items_with_sources() -> None:
    repository = FakeMeetingRepository()
    outcomes = FakeOutcomeRepository(repository)
    client = client_with(repository, outcomes=outcomes)
    meeting_id = UUID(client.post(URL, files={"file": ("a.txt", VALID, "text/plain")}).json()["id"])
    asyncio.run(
        outcomes.replace_for_meeting(
            meeting_id,
            (NewDecision("Ship on Friday", ("Priya",), (0,), 1.0),),
            (NewActionItem("Finish QA", "Bob", "two more days", (1,), 9.0),),
        )
    )

    body = client.get(f"{URL}/{meeting_id}").json()

    assert body["decision_count"] == 1
    assert body["open_action_item_count"] == 1
    [decision] = body["decisions"]
    assert decision["text"] == "Ship on Friday"
    assert decision["made_by"] == ["Priya"]
    assert decision["sources"] == [{"seq": 0, "speaker": "Priya", "start_s": 1.0}]
    [item] = body["action_items"]
    assert {k: item[k] for k in ("task", "owner", "due_text", "status")} == {
        "task": "Finish QA",
        "owner": "Bob",
        "due_text": "two more days",
        "status": "open",
    }
    assert item["sources"] == [{"seq": 1, "speaker": "Bob", "start_s": 9.0}]


def test_delete_removes_the_meeting() -> None:
    repository = FakeMeetingRepository()
    client = client_with(repository)
    meeting_id = client.post(URL, files={"file": ("a.txt", VALID, "text/plain")}).json()["id"]

    response = client.delete(f"{URL}/{meeting_id}")

    assert response.status_code == 204
    assert client.get(f"{URL}/{meeting_id}").status_code == 404
    assert client.get(URL).json()["items"] == []


def test_delete_unknown_meeting_returns_404_problem() -> None:
    response = client_with(FakeMeetingRepository()).delete(f"{URL}/{uuid4()}")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"


def test_delete_forgets_chats_about_only_that_meeting() -> None:
    conversations = FakeConversationRepository()
    client = client_with(FakeMeetingRepository(), conversations=conversations)
    meeting_id = UUID(client.post(URL, files={"file": ("a.txt", VALID, "text/plain")}).json()["id"])
    about_it, across_meetings = uuid4(), uuid4()
    for cid, scope in [(about_it, (meeting_id,)), (across_meetings, (meeting_id, uuid4()))]:
        asyncio.run(
            conversations.save_exchange(Exchange(cid, True, scope, "When?", "Friday.", (), True))
        )

    client.delete(f"{URL}/{meeting_id}")

    assert set(conversations.conversations) == {across_meetings}
