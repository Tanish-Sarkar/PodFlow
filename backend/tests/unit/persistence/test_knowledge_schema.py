import importlib.util
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint, insert
from sqlalchemy.dialects import postgresql

from podflow.persistence.db.models import (
    ArtifactEvidenceEmbedding,
    ArtifactVersion,
    Base,
    ChatMessage,
    KnowledgeArtifact,
    MessageCitation,
    PresentationShare,
    Resource,
    ResourceChunk,
    ResourceVersion,
    StorageOperation,
)
from podflow.schemas.database import (
    ArtifactVersionRead,
    PresentationShareCreate,
    ResourceCreate,
    ResourceRead,
    ResourceUpdate,
    ResourceVersionCreate,
)
from podflow.security.presentation_shares import generate_share_token


def _constraint(table_name: str, constraint_type: type, name: str):
    table = Base.metadata.tables[table_name]
    return next(
        item
        for item in table.constraints
        if isinstance(item, constraint_type) and item.name == name
    )


def test_metadata_has_owner_foreign_keys_and_version_invariants():
    assert next(iter(Resource.__table__.c.owner_id.foreign_keys)).target_fullname == "auth.users.id"
    assert _constraint(
        "resource_versions", UniqueConstraint, "uq_resource_versions_number"
    ).columns.keys() == ["resource_id", "version_number"]
    assert (
        _constraint("artifact_versions", CheckConstraint, "ck_artifact_versions_number_positive")
        is not None
    )
    assert _constraint(
        "processing_run_resources",
        ForeignKeyConstraint,
        "fk_run_resources_version_resource",
    )
    assert ResourceVersion.__table__.c.created_at.type.timezone


def test_chunks_use_unfixed_pgvector_and_record_model_metadata():
    embedding = ResourceChunk.__table__.c.embedding.type
    assert embedding.get_col_spec() == "vector"
    assert ResourceChunk.__table__.c.embedding_model.nullable is False
    assert not any(
        "hnsw" in index.name or "ivfflat" in index.name for index in ResourceChunk.__table__.indexes
    )
    statement = insert(ResourceChunk).values(
        resource_version_id=uuid.uuid4(),
        chunk_index=0,
        text="chunk",
        embedding=[0.2, 0.4],
        embedding_model="embedding-model-id",
    )
    assert "CAST(%(embedding)s AS vector)" in str(statement.compile(dialect=postgresql.dialect()))


def test_artifact_evidence_embeddings_are_versioned_and_record_model_dimensions():
    table = ArtifactEvidenceEmbedding.__table__
    assert table.c.embedding.type.get_col_spec() == "vector"
    assert table.c.embedding_model.primary_key
    assert table.c.dimensions.primary_key
    assert table.c.text_hash.type.length == 64
    assert next(iter(table.c.artifact_version_id.foreign_keys)).target_fullname == (
        "artifact_versions.id"
    )
    statement = insert(ArtifactEvidenceEmbedding).values(
        artifact_version_id=uuid.uuid4(), evidence_id="version:0",
        embedding_model="gemini-embedding-001", dimensions=768,
        text_hash="a" * 64, embedding=[0.2, 0.4],
    )
    assert "CAST(%(embedding)s AS vector)" in str(
        statement.compile(dialect=postgresql.dialect())
    )


def test_artifact_versions_are_versioned_and_store_structured_content():
    assert ArtifactVersion.__table__.c.content.type.__class__.__name__ == "JSONB"
    assert _constraint("artifact_versions", UniqueConstraint, "uq_artifact_versions_number")
    assert KnowledgeArtifact.__table__.c.owner_id.nullable is False


def test_chat_turn_state_and_citations_preserve_pinned_provenance():
    message_table = ChatMessage.__table__
    assert message_table.c.request_id.nullable
    assert message_table.c.request_fingerprint.type.length == 64
    assert message_table.c.status.type.length == 16
    assert message_table.c.retrieval_mode.type.length == 24
    assert any(index.name == "uq_chat_messages_request" for index in message_table.indexes)
    assert any(index.name == "uq_chat_messages_parent" for index in message_table.indexes)
    assert MessageCitation.__table__.c.locator.type.__class__.__name__ == "JSONB"
    assert _constraint(
        "message_citations", ForeignKeyConstraint, "fk_message_citations_artifact_scope"
    )


def test_extraction_attempt_target_and_active_run_index():
    from podflow.persistence.db.models.knowledge import ProcessingRun

    table = ProcessingRun.__table__
    assert table.c.extraction_resource_id.nullable
    assert table.c.lease_expires_at.nullable
    index = next(i for i in table.indexes if i.name == "uq_processing_runs_active_extraction")
    assert index.unique
    predicate = str(index.dialect_options["postgresql"]["where"])
    assert "extraction_resource_id IS NOT NULL" in predicate
    assert "'queued'" in predicate and "'running'" in predicate


def test_knowledge_generation_schema_supports_idempotency_and_single_publication():
    from podflow.persistence.db.models.knowledge import ProcessingRun

    run_table = ProcessingRun.__table__
    assert run_table.c.knowledge_request_key.type.length == 128
    assert run_table.c.request_fingerprint.type.length == 64
    request_index = next(
        i for i in run_table.indexes if i.name == "uq_processing_runs_owner_knowledge_request"
    )
    assert request_index.unique
    assert "knowledge_request_key IS NOT NULL" in str(
        request_index.dialect_options["postgresql"]["where"]
    )
    run_artifact_index = next(
        i
        for i in ArtifactVersion.__table__.indexes
        if i.name == "uq_artifact_versions_originating_run"
    )
    assert run_artifact_index.unique


def test_storage_operation_persists_owner_scoped_recovery_intents():
    table = StorageOperation.__table__
    assert next(iter(table.c.owner_id.foreign_keys)).target_fullname == "auth.users.id"
    assert table.c.resource_id.nullable
    assert _constraint("storage_operations", UniqueConstraint, "uq_storage_operations_kind_path")
    assert (
        _constraint("storage_operations", CheckConstraint, "ck_storage_operations_owner_path")
        is not None
    )
    index = next(i for i in table.indexes if i.name == "uq_storage_operations_active_upload")
    assert index.unique
    assert "status = 'pending'" in str(index.dialect_options["postgresql"]["where"])


def test_migration_declares_owner_policy_for_each_new_table():
    migration_path = (
        Path(__file__).parents[3]
        / "alembic"
        / "versions"
        / "0003_initial_knowledge_schema.py"
    )
    spec = importlib.util.spec_from_file_location("knowledge_schema_migration", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    assert set(migration.OWNER_PREDICATES) == set(migration.APPLICATION_TABLES)
    assert "Base.metadata" not in migration_path.read_text(encoding="utf-8")
    assert all("app.user_id" in predicate for predicate in migration.OWNER_PREDICATES.values())


def test_share_resolver_checks_expiry_revocation_and_returns_only_snapshot():
    migration_path = (
        Path(__file__).parents[3]
        / "alembic"
        / "versions"
        / "0003_initial_knowledge_schema.py"
    )
    source = migration_path.read_text(encoding="utf-8")
    resolver = source.split("CREATE FUNCTION public.resolve_presentation_share", 1)[1]
    resolver = resolver.split("$$;", 1)[0]
    assert "SELECT p.snapshot" in resolver
    assert "s.revoked_at IS NULL" in resolver
    assert "s.expires_at > statement_timestamp()" in resolver


def test_resource_create_validates_resource_kind_and_url():
    resource = ResourceCreate(kind="url", submitted_url="https://example.com/a")
    assert str(resource.submitted_url) == "https://example.com/a"
    assert ResourceCreate(kind="upload").submitted_url is None

    with pytest.raises(ValidationError):
        ResourceCreate(kind="url")
    with pytest.raises(ValidationError):
        ResourceCreate(kind="upload", submitted_url="https://example.com")


def test_storage_path_and_version_number_are_validated():
    data = ResourceVersionCreate(
        version_number=1,
        content_hash="sha256:abc",
        storage_object_path="private/user/source.pdf",
    )
    assert data.version_number == 1
    with pytest.raises(ValidationError):
        ResourceVersionCreate(version_number=0, content_hash="sha256:abc")

    assert ResourceUpdate(title="Updated title").title == "Updated title"
    with pytest.raises(ValidationError):
        ResourceUpdate()


def test_share_create_accepts_expiry_but_generates_hash_server_side():
    share = PresentationShareCreate(expires_at="2030-01-01T00:00:00Z")
    issued = generate_share_token()
    assert share.expires_at.year == 2030
    assert len(issued.token_hash) == 64
    assert issued.token_hash != issued.bearer_token
    assert "token_hash" not in PresentationShareCreate.model_fields
    with pytest.raises(ValidationError):
        PresentationShareCreate(
            token_hash="bearer-token-is-not-a-public-input", expires_at="2030-01-01T00:00:00Z"
        )


def test_read_models_serialize_orm_attributes():
    owner_id = uuid.uuid4()
    resource = Resource(
        id=uuid.uuid4(),
        owner_id=owner_id,
        kind="upload",
        submitted_url=None,
        title="Research PDF",
        created_at="2026-10-25T00:00:00+00:00",
        updated_at="2026-10-25T00:00:00+00:00",
    )
    output = ResourceRead.model_validate(resource)
    assert output.owner_id == owner_id
    assert output.title == "Research PDF"

    artifact_version = ArtifactVersion(
        id=uuid.uuid4(),
        artifact_id=uuid.uuid4(),
        version_number=2,
        originating_run_id=None,
        content={"thesis": "A structured snapshot"},
        created_at="2026-10-25T00:00:00+00:00",
    )
    artifact_output = ArtifactVersionRead.model_validate(artifact_version)
    assert artifact_output.content["thesis"] == "A structured snapshot"


def test_presentation_share_token_hash_is_not_returned_by_orm_model():
    assert "token_hash" in PresentationShare.__table__.columns
    # No share read schema exists: callers must expose only resolved snapshots.
    from podflow.schemas import database

    assert not hasattr(database, "PresentationShareRead")
