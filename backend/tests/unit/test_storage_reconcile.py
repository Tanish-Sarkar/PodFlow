import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from podflow.storage import reconcile

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class Result:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value

    def scalar_one_or_none(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        return self.value


class Session:
    def __init__(self, results):
        self.results = iter(results)

    async def execute(self, statement, params=None):
        return Result(next(self.results))

    async def flush(self):
        pass


def operation():
    return SimpleNamespace(
        id=uuid.uuid4(), storage_path="owner/file", created_at=NOW - timedelta(hours=1),
        status="pending", attempt_count=0, last_error_code=None,
    )


def test_dry_run_and_referenced_objects_never_delete(monkeypatch):
    async def unexpected(*args):
        pytest.fail("Storage must not be touched")

    monkeypatch.setattr(reconcile, "storage_request", unexpected)
    item = operation()
    dry_run = Session([True, NOW, [item], None, None])
    result = asyncio.run(reconcile.retry_pending_deletions(dry_run, "", apply=False))
    assert result == {"pending": 1, "eligible": 1, "removed": 0,
                      "confirmed_absent": 0, "failed": 0}
    referenced = Session([True, NOW, [item], uuid.uuid4(), None])
    result = asyncio.run(
        reconcile.retry_pending_deletions(referenced, "Bearer token", apply=True)
    )
    assert result["eligible"] == 0 and item.status == "pending"


def test_eligible_delete_succeeds_or_remains_pending(monkeypatch):
    async def removed(*args):
        return None

    item = operation()
    monkeypatch.setattr(reconcile, "storage_request", removed)
    result = asyncio.run(reconcile.retry_pending_deletions(
        Session([True, NOW, [item], None, None]), "Bearer token", apply=True
    ))
    assert result["removed"] == 1 and item.status == "completed"

    async def failed(*args):
        raise HTTPException(502, "Storage unavailable")

    item = operation()
    monkeypatch.setattr(reconcile, "storage_request", failed)
    result = asyncio.run(reconcile.retry_pending_deletions(
        Session([True, NOW, [item], None, None]), "Bearer token", apply=True
    ))
    assert result["failed"] == 1 and item.status == "pending"
    assert item.last_error_code == "storage_request_failed"


def test_rejects_database_role_without_global_visibility():
    with pytest.raises(PermissionError):
        asyncio.run(reconcile.retry_pending_deletions(Session([False]), ""))


def test_empty_delete_requires_explicit_project_confirmation_and_missing_metadata(monkeypatch):
    async def empty(*args):
        raise reconcile.StorageRemovalUnconfirmed()

    monkeypatch.setattr(reconcile, "storage_request", empty)
    for confirmed, absent, expected in [(False, None, "pending"), (True, False, "pending"),
                                        (True, True, "completed")]:
        item = operation()
        results = [True, NOW, [item], None, None]
        if confirmed:
            results.append(absent)
        asyncio.run(reconcile.retry_pending_deletions(
            Session(results), "Bearer token", apply=True, confirm_storage_project=confirmed,
        ))
        assert item.status == expected


def test_abandoned_upload_cleanup_preserves_referenced_objects(monkeypatch):
    deleted = []

    async def remove(method, path, token):
        deleted.append(path)

    monkeypatch.setattr(reconcile, "storage_request", remove)
    referenced = operation()
    abandoned = operation()
    abandoned.storage_path = "owner/abandoned"
    session = Session([True, NOW, [referenced, abandoned], uuid.uuid4(), None])
    result = asyncio.run(reconcile.retry_abandoned_uploads(
        session, "Bearer operator", apply=True
    ))
    assert result == {"candidates": 2, "eligible": 1, "removed": 1, "failed": 0}
    assert referenced.status == "pending"
    assert abandoned.status == "aborted"
    assert deleted == ["owner/abandoned"]


def test_abandoned_upload_failure_retains_tombstone(monkeypatch):
    async def failed(*args):
        raise HTTPException(502, "ambiguous")

    monkeypatch.setattr(reconcile, "storage_request", failed)
    item = operation()
    result = asyncio.run(reconcile.retry_abandoned_uploads(
        Session([True, NOW, [item], None]), "Bearer operator", apply=True
    ))
    assert result["failed"] == 1
    assert item.status == "pending" and item.last_error_code == "storage_request_failed"
