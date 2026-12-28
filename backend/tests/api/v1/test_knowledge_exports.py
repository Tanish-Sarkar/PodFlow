import io
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from docx import Document
from fastapi.testclient import TestClient

from podflow.api.app import create_app
from podflow.api.dependencies.auth import get_current_user, get_verified_subject
from podflow.api.v1 import knowledge_exports
from podflow.persistence.db.session import get_db


class Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


@pytest.mark.parametrize(
    ("stored_version", "status", "detail"),
    [
        (None, 404, "Artifact version not found"),
        (SimpleNamespace(content={}), 409, "Artifact version cannot be exported as PDF"),
    ],
)
def test_pdf_export_rejects_unavailable_versions_before_conversion(
    monkeypatch, stored_version, status, detail
):
    owner_id, artifact_id, version_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    class FakeDb:
        async def execute(self, statement):
            assert "knowledge_artifacts.owner_id" in str(statement)
            assert set(statement.compile().params.values()) == {owner_id, artifact_id, version_id}
            return Result(stored_version)

    @asynccontextmanager
    async def fake_transaction(subject):
        assert subject == owner_id
        yield FakeDb()

    async def unexpected_conversion(*_args):
        pytest.fail("An unavailable version must never be sent to the PDF converter")

    monkeypatch.setattr(knowledge_exports, "owner_transaction", fake_transaction)
    monkeypatch.setattr(knowledge_exports, "convert_docx_to_pdf", unexpected_conversion)
    app = create_app()
    app.dependency_overrides[get_verified_subject] = lambda: owner_id
    response = TestClient(app).get(
        f"/api/v1/artifacts/{artifact_id}/versions/{version_id}/export/pdf"
    )

    assert response.status_code == status
    assert response.json() == {"detail": detail}


def test_markdown_export_requires_authentication():
    async def fake_db():
        yield object()

    app = create_app()
    app.dependency_overrides[get_db] = fake_db
    client = TestClient(app)
    response = client.get(
        f"/api/v1/artifacts/{uuid.uuid4()}/versions/{uuid.uuid4()}/export/markdown"
    )
    assert response.status_code == 401


def test_markdown_export_is_owner_scoped_and_uses_immutable_version(monkeypatch):
    owner_id, artifact_id, version_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    source_version_id = uuid.uuid4()
    content = {
        "schema_version": "1.0",
        "title": "Source-grounded artifact",
        "summary": "This is the saved summary.",
        "evidence_assessment": "sufficient",
        "sections": [],
        "key_findings": [{
            "text": "A useful finding.",
            "references": [{
                "passage_id": "v1:p0001:abc",
                "resource_id": str(uuid.uuid4()),
                "resource_version_id": str(source_version_id),
                "source_title": "A source",
                "source_url": "https://example.com",
                "excerpt": "Exact saved evidence.",
                "locators": [{"kind": "page", "page": 2, "start": 0, "end": 21}],
            }],
        }],
        "relationships": [],
        "open_questions": [],
        "limitations": [],
        "sources": [],
    }
    version = SimpleNamespace(
        id=version_id,
        artifact_id=artifact_id,
        version_number=1,
        content=content,
    )

    class FakeDb:
        async def execute(self, statement):
            sql = str(statement)
            assert "knowledge_artifacts.owner_id" in sql
            return Result(version)

    async def fake_db():
        yield FakeDb()

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(auth_user_id=owner_id)
    app.dependency_overrides[get_db] = fake_db

    response = TestClient(app).get(
        f"/api/v1/artifacts/{artifact_id}/versions/{version_id}/export/markdown"
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["cache-control"] == "private, no-store"
    assert "attachment;" in response.headers["content-disposition"]
    assert f"`{source_version_id}`" in response.text
    assert "Exact saved evidence." in response.text


def test_markdown_export_returns_not_found_for_unowned_version():
    class FakeDb:
        async def execute(self, statement):
            return Result(None)

    async def fake_db():
        yield FakeDb()

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(auth_user_id=uuid.uuid4())
    app.dependency_overrides[get_db] = fake_db
    response = TestClient(app).get(
        f"/api/v1/artifacts/{uuid.uuid4()}/versions/{uuid.uuid4()}/export/markdown"
    )

    assert response.status_code == 404


def test_word_export_reads_owner_version_and_contains_cited_evidence():
    owner_id, artifact_id, version_id, source_id = (uuid.uuid4() for _ in range(4))
    version = SimpleNamespace(version_number=1, content={
        "schema_version": "1.0", "title": "Test artifact", "summary": "Summary",
        "evidence_assessment": "sufficient", "sections": [],
        "key_findings": [{"text": "Supported finding", "references": [{
            "passage_id": "passage-1", "resource_id": str(uuid.uuid4()),
            "resource_version_id": str(source_id), "source_title": "Source",
            "source_url": "https://example.com", "excerpt": "Source evidence",
            "locators": [{"kind": "page", "page": 2}],
        }]}],
        "relationships": [], "open_questions": [], "limitations": [], "sources": [],
    })

    class FakeDb:
        async def execute(self, statement):
            assert "knowledge_artifacts.owner_id" in str(statement)
            return Result(version)

    async def fake_db():
        yield FakeDb()

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(auth_user_id=owner_id)
    app.dependency_overrides[get_db] = fake_db
    response = TestClient(app).get(
        f"/api/v1/artifacts/{artifact_id}/versions/{version_id}/export/docx"
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    text = "\n".join(p.text for p in Document(io.BytesIO(response.content)).paragraphs)
    assert "Supported finding [1]" in text
    assert "Source evidence" in text
    assert str(source_id) in text
