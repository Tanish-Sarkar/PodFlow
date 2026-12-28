import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from podflow.api.app import create_app
from podflow.api.dependencies.auth import get_verified_subject
from podflow.api.v1 import resource_extraction


@pytest.mark.parametrize("blocked", [True, False])
def test_extraction_status_only_advertises_usable_latest_version(monkeypatch, blocked):
    owner_id, resource_id, run_id, version_id = (uuid.uuid4() for _ in range(4))
    challenge = (
        "A quick browser check, then you're on your way. This is a measure against bots "
        "and malicious requests. Your browser is given a calculation task."
    )
    rows = iter([
        SimpleNamespace(kind="url"),
        SimpleNamespace(id=run_id, status="succeeded", failure_code=None),
        SimpleNamespace(id=version_id, extracted_text=challenge if blocked else "Article text."),
    ])

    class Session:
        async def execute(self, _statement):
            row = next(rows)
            return SimpleNamespace(scalar_one_or_none=lambda: row)

    @asynccontextmanager
    async def transaction(owner):
        assert owner == owner_id
        yield Session()

    app = create_app()
    app.dependency_overrides[get_verified_subject] = lambda: owner_id
    monkeypatch.setattr(resource_extraction, "_transaction", transaction)
    response = TestClient(app).get(f"/api/v1/resources/{resource_id}/extraction")
    assert response.status_code == 200
    assert response.json() == {
        "status": "failed" if blocked else "succeeded",
        "failure_code": "browser_verification_required" if blocked else None,
        "run_id": str(run_id),
        "version_id": None if blocked else str(version_id),
    }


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
