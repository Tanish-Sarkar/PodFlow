from fastapi.testclient import TestClient

from podflow.api.v1 import health


def test_health_live(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_ready(client: TestClient, monkeypatch) -> None:
    class Session:
        async def execute(self, statement):
            pass

    async def get_db():
        yield Session()

    monkeypatch.setattr(health, "get_db", get_db)
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_ready_reports_connection_failure(client: TestClient, monkeypatch) -> None:
    async def get_db():
        raise ConnectionError("private database details")
        yield

    monkeypatch.setattr(health, "get_db", get_db)
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "error"}


def test_health_ready_reports_query_failure(client: TestClient, monkeypatch) -> None:
    class Session:
        async def execute(self, statement):
            raise ConnectionError("private database details")

    async def get_db():
        yield Session()

    monkeypatch.setattr(health, "get_db", get_db)
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "error"}
