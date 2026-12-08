from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.fakes import FakeEmbedder


def test_ready_against_real_database(database_url: str) -> None:
    with TestClient(
        create_app(Settings(app_env="test", database_url=database_url), FakeEmbedder())
    ) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"db": "ok"}}


def test_not_ready_when_database_does_not_exist(database_url: str) -> None:
    missing = database_url.rsplit("/", 1)[0] + "/no_such_database"
    with TestClient(
        create_app(Settings(app_env="test", database_url=missing), FakeEmbedder())
    ) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
