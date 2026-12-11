import uuid

from fastapi.testclient import TestClient

from podflow.api.app import create_app
from podflow.api.dependencies.auth import get_verified_subject
from podflow.api.v1 import knowledge_runs
from podflow.knowledge.runs import KnowledgeRunError, RunReservation


def test_generation_requires_authentication():
    client = TestClient(create_app())
    response = client.post(
        "/api/v1/knowledge/runs",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"resource_ids": [str(uuid.uuid4())]},
    )
    assert response.status_code == 401


def test_repeating_completed_request_returns_the_same_artifact(monkeypatch):
    owner_id = uuid.uuid4()
    run_id, artifact_id, version_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    resource_id, key = uuid.uuid4(), uuid.uuid4()
    saved = {}
    calls = []

    async def reserve(owner, idempotency_key, resource_ids):
        assert owner == owner_id
        assert idempotency_key == str(key)
        assert resource_ids == [resource_id]
        if idempotency_key in saved:
            return RunReservation(run_id, "succeeded", False, 1, artifact_id, version_id)
        saved[idempotency_key] = True
        return RunReservation(run_id, "running", True, 1)

    async def execute(owner, reservation):
        calls.append(reservation.run_id)
        return RunReservation(run_id, "succeeded", False, 1, artifact_id, version_id)

    monkeypatch.setattr(knowledge_runs, "reserve_knowledge_run", reserve)
    monkeypatch.setattr(knowledge_runs, "execute_knowledge_run", execute)
    app = create_app()
    app.dependency_overrides[get_verified_subject] = lambda: owner_id
    client = TestClient(app)
    request = {
        "headers": {"Idempotency-Key": str(key)},
        "json": {"resource_ids": [str(resource_id)]},
    }

    first = client.post("/api/v1/knowledge/runs", **request)
    repeated = client.post("/api/v1/knowledge/runs", **request)

    assert first.status_code == repeated.status_code == 200
    assert first.json() == repeated.json() == {
        "run_id": str(run_id),
        "status": "succeeded",
        "failure_code": None,
        "artifact_id": str(artifact_id),
        "artifact_version_id": str(version_id),
    }
    assert calls == [run_id]
    assert first.headers["cache-control"] == "private, no-store"


def test_failed_generation_retries_with_the_same_key(monkeypatch):
    owner_id, key, resource_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    run_id, artifact_id, version_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    attempt = 0

    async def reserve(*args):
        nonlocal attempt
        attempt += 1
        return RunReservation(run_id, "running", True, attempt)

    async def execute(owner, reservation):
        if reservation.attempt == 1:
            return RunReservation(run_id, "failed", False, 1, failure_code="provider_timeout")
        return RunReservation(run_id, "succeeded", False, 2, artifact_id, version_id)

    monkeypatch.setattr(knowledge_runs, "reserve_knowledge_run", reserve)
    monkeypatch.setattr(knowledge_runs, "execute_knowledge_run", execute)
    app = create_app()
    app.dependency_overrides[get_verified_subject] = lambda: owner_id
    client = TestClient(app)
    payload = {"resource_ids": [str(resource_id)]}
    headers = {"Idempotency-Key": str(key)}

    failed = client.post("/api/v1/knowledge/runs", headers=headers, json=payload)
    retried = client.post("/api/v1/knowledge/runs", headers=headers, json=payload)

    assert failed.status_code == 200
    assert failed.json()["failure_code"] == "provider_timeout"
    assert failed.json()["artifact_id"] is None
    assert retried.status_code == 200
    assert retried.json()["artifact_id"] == str(artifact_id)
    assert attempt == 2


def test_owner_scoped_missing_source_error_is_not_leaked(monkeypatch):
    owner_id, key, resource_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async def reserve(*args):
        raise KnowledgeRunError("source_not_found", 404)

    monkeypatch.setattr(knowledge_runs, "reserve_knowledge_run", reserve)
    app = create_app()
    app.dependency_overrides[get_verified_subject] = lambda: owner_id

    response = TestClient(app).post(
        "/api/v1/knowledge/runs",
        headers={"Idempotency-Key": str(key)},
        json={"resource_ids": [str(resource_id)]},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "source_not_found"


def test_generation_request_rejects_duplicate_sources_before_service_call(monkeypatch):
    owner_id, key, resource_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    async def unexpected(*args):
        raise AssertionError("invalid request reached generation service")

    monkeypatch.setattr(knowledge_runs, "reserve_knowledge_run", unexpected)
    app = create_app()
    app.dependency_overrides[get_verified_subject] = lambda: owner_id

    response = TestClient(app).post(
        "/api/v1/knowledge/runs",
        headers={"Idempotency-Key": str(key)},
        json={"resource_ids": [str(resource_id), str(resource_id)]},
    )

    assert response.status_code == 422
