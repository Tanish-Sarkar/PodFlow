import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

from fastapi.testclient import TestClient

from podflow.api.app import create_app
from podflow.api.dependencies.auth import get_verified_subject
from podflow.api.v1 import resource_extraction


def test_extraction_routes_require_authentication():
    client = TestClient(create_app())
    resource_id = uuid.uuid4()
    version_id = uuid.uuid4()
    assert client.get(f"/api/v1/resources/{resource_id}/extraction").status_code == 401
    assert client.post(f"/api/v1/resources/{resource_id}/extraction", json={}).status_code == 401
    assert client.get(f"/api/v1/resources/{resource_id}/versions/{version_id}").status_code == 401


def test_start_commits_attempt_before_network_work(monkeypatch):
    owner_id = uuid.uuid4()
    run_id = uuid.uuid4()
    events = []
    app = create_app()
    app.dependency_overrides[get_verified_subject] = lambda: owner_id

    @asynccontextmanager
    async def transaction(owner):
        assert owner == owner_id
        events.append("begin")
        yield object()
        events.append("commit")

    async def start(db, owner, resource, expected):
        events.append("start")
        return SimpleNamespace(
            run=SimpleNamespace(id=run_id), started=True, submitted_url="https://example.com/",
            storage_path=None, source_name=None, source_hash=None,
        )

    async def execute(owner, resource, attempt, url):
        assert owner == owner_id and attempt == run_id
        assert events == ["begin", "start", "commit"]
        events.append("fetch")

    async def status(db, owner, resource):
        return {"status": "succeeded", "run_id": str(run_id), "version_id": None}

    monkeypatch.setattr(resource_extraction, "_transaction", transaction)
    monkeypatch.setattr(resource_extraction, "start_extraction", start)
    monkeypatch.setattr(resource_extraction, "execute_extraction", execute)
    monkeypatch.setattr(resource_extraction, "_status", status)
    response = TestClient(app).post(f"/api/v1/resources/{uuid.uuid4()}/extraction", json={})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["run_id"] == str(run_id)
