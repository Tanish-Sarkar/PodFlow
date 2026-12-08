import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from podflow.extraction.service import (
    ExtractionError,
    complete_extraction,
    fail_extraction,
    start_extraction,
)
from podflow.persistence.db.models.knowledge import ProcessingRun, Resource, ResourceVersion

NOW = datetime(2026, 1, 1, tzinfo=UTC)
OWNER = uuid.uuid4()
RESOURCE = uuid.uuid4()


class Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar_one(self):
        return self.value


class Session:
    def __init__(self, *results):
        self.results = iter(results)
        self.added = []

    async def execute(self, statement):
        return Result(next(self.results))

    def add(self, value):
        self.added.append(value)

    async def flush(self):
        pass


def resource():
    return Resource(id=RESOURCE, owner_id=OWNER, kind="url", submitted_url="https://example.com/")


def run(expires=NOW + timedelta(seconds=10), status="running"):
    return ProcessingRun(
        id=uuid.uuid4(), owner_id=OWNER, extraction_resource_id=RESOURCE,
        status=status, lease_expires_at=expires,
    )


def test_first_attempt_uses_database_clock_and_starts_with_lease():
    db = Session(resource(), None, NOW)
    result = asyncio.run(start_extraction(db, OWNER, RESOURCE))
    assert result.started and result.submitted_url == "https://example.com/"
    assert result.run.lease_expires_at == NOW + timedelta(seconds=60)


def test_active_attempt_is_reused():
    active = run()
    result = asyncio.run(start_extraction(Session(resource(), active, NOW), OWNER, RESOURCE))
    assert not result.started and result.run is active


def test_expired_attempt_is_interrupted_and_retry_starts():
    old = run(expires=NOW)
    db = Session(resource(), old, NOW)
    result = asyncio.run(start_extraction(db, OWNER, RESOURCE, old.id))
    assert old.status == "failed" and old.failure_code == "interrupted"
    assert result.started and result.run.id != old.id


def test_stale_retry_does_not_start_new_attempt():
    old = run(status="failed")
    result = asyncio.run(start_extraction(Session(resource(), old, NOW), OWNER, RESOURCE))
    assert not result.started and result.run is old


def test_failure_fences_expired_attempt():
    old = run(expires=NOW)
    with pytest.raises(ExtractionError, match="attempt_expired"):
        asyncio.run(
            fail_extraction(Session(resource(), old, NOW), OWNER, RESOURCE, old.id, "timeout")
        )
    assert old.status == "running"


def test_completion_reuses_unchanged_version_and_links_run():
    active = run()
    metadata = {"final_url": "https://example.com/"}
    version = ResourceVersion(
        id=uuid.uuid4(), resource_id=RESOURCE, version_number=1,
        content_hash="old", extracted_text="Readable text", source_metadata=metadata,
    )
    db = Session(resource(), active, NOW, version)
    result = asyncio.run(complete_extraction(
        db, OWNER, RESOURCE, active.id, "Readable text", metadata, "a" * 64, NOW
    ))
    assert result is version
    assert active.status == "succeeded"
    assert db.added[0].resource_version_id == version.id


def test_changed_version_is_saved_and_limit_preserves_existing():
    active = run()
    previous = ResourceVersion(
        id=uuid.uuid4(), resource_id=RESOURCE, version_number=10,
        content_hash="old", extracted_text="Old text", source_metadata={},
    )
    db = Session(resource(), active, NOW, previous)
    with pytest.raises(ExtractionError, match="version_limit"):
        asyncio.run(complete_extraction(
            db, OWNER, RESOURCE, active.id, "New text", {}, "a" * 64, NOW
        ))
    assert active.status == "running" and not db.added


def test_completion_creates_next_version_with_provenance():
    active = run()
    previous = ResourceVersion(
        id=uuid.uuid4(), resource_id=RESOURCE, version_number=1,
        content_hash="old", extracted_text="Old text", source_metadata={},
    )
    db = Session(resource(), active, NOW, previous)
    metadata = {"final_url": "https://example.com/", "parser": "trafilatura"}
    version = asyncio.run(complete_extraction(
        db, OWNER, RESOURCE, active.id, "New text", metadata, "a" * 64, NOW
    ))
    assert version.version_number == 2
    assert version.extracted_text == "New text" and version.source_metadata == metadata
    assert db.added[1].resource_version_id == version.id
    assert active.model_metadata["body_hash"] == "a" * 64


def test_missing_owned_resource_is_rejected():
    with pytest.raises(ExtractionError, match="resource_not_found"):
        asyncio.run(start_extraction(Session(None), OWNER, RESOURCE))


def test_markdown_attempt_uses_valid_owner_storage_reference():
    upload = Resource(
        id=RESOURCE, owner_id=OWNER, kind="upload", title="notes.md",
        metadata_json={"storage_path": f"{OWNER}/file", "sha256": "a" * 64},
    )
    result = asyncio.run(start_extraction(Session(upload, None, NOW), OWNER, RESOURCE))
    assert result.started
    assert result.storage_path == f"{OWNER}/file"
    assert result.source_hash == "a" * 64


def test_markdown_attempt_rejects_other_owner_path():
    upload = Resource(
        id=RESOURCE, owner_id=OWNER, kind="upload", title="notes.md",
        metadata_json={"storage_path": f"{uuid.uuid4()}/file", "sha256": "a" * 64},
    )
    with pytest.raises(ExtractionError, match="invalid_storage_reference"):
        asyncio.run(start_extraction(Session(upload), OWNER, RESOURCE))


def test_legacy_doc_attempt_has_clear_unsupported_status():
    upload = Resource(
        id=RESOURCE, owner_id=OWNER, kind="upload", title="legacy.doc",
        metadata_json={"storage_path": f"{OWNER}/file", "sha256": "a" * 64},
    )
    with pytest.raises(ExtractionError, match="unsupported_source"):
        asyncio.run(start_extraction(Session(upload), OWNER, RESOURCE))
