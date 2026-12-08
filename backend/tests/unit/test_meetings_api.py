from fastapi.testclient import TestClient

from app.api.deps import get_meeting_repository
from app.config import Settings
from app.main import create_app
from tests.fakes import FakeMeetingRepository

VALID = b"[00:00:01] Priya: Let's ship on Friday.\n[00:00:09] Bob: QA needs two more days.\n"
URL = "/api/v1/meetings"


def client_with(repository: FakeMeetingRepository, max_upload_bytes: int = 1024) -> TestClient:
    app = create_app(Settings(app_env="test", max_upload_bytes=max_upload_bytes))
    app.dependency_overrides[get_meeting_repository] = lambda: repository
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
