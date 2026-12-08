from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_database_probe
from app.config import Settings
from app.domain.errors import DependencyUnavailableError
from app.main import create_app
from app.services.ports import DatabaseProbe


class FakeProbe:
    def __init__(self, reachable: bool) -> None:
        self._reachable = reachable

    async def ping(self) -> None:
        if not self._reachable:
            raise DependencyUnavailableError("db")


def app_with_probe(probe: DatabaseProbe) -> FastAPI:
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_database_probe] = lambda: probe
    return app


def test_health_returns_ok() -> None:
    client = TestClient(create_app(Settings(app_env="test")))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_when_database_is_reachable() -> None:
    client = TestClient(app_with_probe(FakeProbe(reachable=True)))

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"db": "ok"}}


def test_not_ready_when_database_is_unreachable() -> None:
    client = TestClient(app_with_probe(FakeProbe(reachable=False)))

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "checks": {"db": "unavailable"}}


def test_openapi_spec_is_served() -> None:
    client = TestClient(create_app(Settings(app_env="test")))

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert {"/health", "/health/ready"} <= set(response.json()["paths"])
