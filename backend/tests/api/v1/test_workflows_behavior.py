import asyncio
import hashlib
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response

from podflow.api.access_logs import ShareTokenRedactionFilter
from podflow.api.dependencies import auth
from podflow.api.v1 import workflows
from podflow.persistence.db.models.knowledge import (
    ArtifactVersion,
    Conversation,
    KnowledgeArtifact,
    Resource,
)
from podflow.persistence.db.models.user import UserProfile
from podflow.schemas.database import (
    ConversationAttachmentsUpdate,
    ConversationRead,
    ResourceBatchCreate,
)
from podflow.security.resource_probe import ProbeFailure


def run_sync(coroutine):
    """Drive coroutines whose mocked dependencies complete without external I/O."""
    return asyncio.run(coroutine)


@pytest.mark.parametrize("found", [True, False])
def test_delete_artifact_is_scoped_to_the_owner(found):
    artifact_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    db = FakeSession([FakeResult(scalar=artifact_id if found else None)])
    user = SimpleNamespace(auth_user_id=owner_id)
    if found:
        run_sync(workflows.delete_artifact(artifact_id, user, db))
    else:
        with pytest.raises(HTTPException) as error:
            run_sync(workflows.delete_artifact(artifact_id, user, db))
        assert error.value.status_code == 404
    statement = db.statements[0]
    params = statement.compile().params
    assert artifact_id in params.values()
    assert owner_id in params.values()


@pytest.mark.parametrize("found", [True, False])
def test_delete_conversation_is_scoped_to_the_owner(found):
    conversation_id, owner_id = uuid.uuid4(), uuid.uuid4()
    db = FakeSession([FakeResult(scalar=conversation_id if found else None)])
    user = SimpleNamespace(auth_user_id=owner_id)
    if found:
        run_sync(workflows.delete_conversation(conversation_id, user, db))
    else:
        with pytest.raises(HTTPException) as error:
            run_sync(workflows.delete_conversation(conversation_id, user, db))
        assert error.value.status_code == 404
    params = db.statements[0].compile().params
    assert conversation_id in params.values()
    assert owner_id in params.values()


class UploadRequest:
    headers = {"authorization": "Bearer test-token"}

    async def stream(self):
        yield b"%PDF-1.7\nexample"


class FakeResult:
    def __init__(self, scalar=None, scalars=(), rows=(), rowcount=1):
        self._scalar = scalar
        self._scalars = list(scalars)
        self._rows = list(rows)
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return iter(self._scalars)

    def all(self):
        return self._rows


class FakeScalarRows:
    def __init__(self, result):
        self.result = result

    def all(self):
        return self.result.scalars()


class FakeSession:
    def __init__(self, results=()):
        self.results = list(results)
        self.statements = []
        self.added = []
        self.added_many = []

    async def execute(self, statement, *args, **kwargs):
        self.statements.append(statement)
        return self.results.pop(0) if self.results else FakeResult()

    async def scalars(self, statement, *args, **kwargs):
        self.statements.append(statement)
        return FakeScalarRows(self.results.pop(0) if self.results else FakeResult())

    def add(self, value):
        self.added.append(value)

    def add_all(self, values):
        self.added_many.extend(values)

    async def flush(self):
        return None


def test_owned_conversation_can_lock_scope_writers():
    conversation_id, owner_id = uuid.uuid4(), uuid.uuid4()
    conversation = Conversation(id=conversation_id, owner_id=owner_id)
    db = FakeSession([FakeResult(scalar=conversation)])

    result = run_sync(workflows._owned_conversation(
        db, conversation_id, owner_id, lock_for_update=True
    ))

    assert result is conversation
    assert "FOR UPDATE" in str(db.statements[0]).upper()


def test_chat_message_refresh_includes_pinned_scope_and_citation_snapshot():
    from podflow.persistence.db.models.knowledge import ChatMessage, MessageCitation

    message_id, artifact_version_id, source_version_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    message = ChatMessage(
        id=message_id,
        conversation_id=uuid.uuid4(),
        role="assistant",
        content="A cited answer. [1]",
        created_at=datetime.now(UTC),
        status=None,
        attempt=0,
        retrieval_mode="keyword_fallback",
    )
    citation = MessageCitation(
        message_id=message_id,
        citation_order=1,
        artifact_version_id=artifact_version_id,
        artifact_title="Operating Systems v2",
        evidence_id=f"{artifact_version_id}:3",
        resource_version_id=source_version_id,
        source_title="Process model",
        quote="Each process has a private address space.",
        locator={"items": [{"kind": "page", "page": 4}]},
    )
    db = FakeSession([
        FakeResult(scalars=[artifact_version_id]),
        FakeResult(scalars=[citation]),
    ])

    result = run_sync(workflows._chat_message_read(db, message))

    assert result.artifact_version_ids == [artifact_version_id]
    assert result.retrieval_mode == "keyword_fallback"
    assert result.citations[0].artifact_version_id == artifact_version_id
    assert result.citations[0].source_version_id == source_version_id
    assert result.citations[0].excerpt == "Each process has a private address space."
    assert result.citations[0].locator == {"items": [{"kind": "page", "page": 4}]}


def test_chat_question_accepts_then_processes_once(monkeypatch):
    from podflow.chat.turns import AcceptedTurn
    from podflow.schemas.database import ChatMessageCreate, ChatMessageRead, ChatTurnRead

    owner_id, conversation_id, message_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    user = UserProfile(id=uuid.uuid4(), auth_user_id=owner_id)
    calls = []

    async def accept(*args):
        calls.append(("accept", args))
        return AcceptedTurn(message_id, "pending", True)

    async def process(*args):
        calls.append(("process", args))

    async def read(*args):
        calls.append(("read", args))
        item = ChatMessageRead(
            id=message_id, role="user", content="Question", created_at=datetime.now(UTC),
            status="answered",
        )
        return ChatTurnRead(question=item)

    monkeypatch.setattr(workflows, "accept_question", accept)
    monkeypatch.setattr(workflows, "process_chat_turn", process)
    monkeypatch.setattr(workflows, "_chat_turn_read", read)

    result = run_sync(workflows.create_user_message(
        conversation_id,
        ChatMessageCreate(request_id=uuid.uuid4(), content="Question"),
        user,
    ))

    assert [call[0] for call in calls] == ["accept", "process", "read"]
    assert result.question.status == "answered"


def test_empty_scope_does_not_start_chat_generation(monkeypatch):
    from podflow.chat.turns import ChatTurnError
    from podflow.schemas.database import ChatMessageCreate

    async def reject(*args):
        raise ChatTurnError(409, "empty_artifact_scope")

    async def should_not_process(*args):
        pytest.fail("provider generation must not run for empty scope")

    monkeypatch.setattr(workflows, "accept_question", reject)
    monkeypatch.setattr(workflows, "process_chat_turn", should_not_process)
    with pytest.raises(HTTPException) as error:
        run_sync(workflows.create_user_message(
            uuid.uuid4(),
            ChatMessageCreate(request_id=uuid.uuid4(), content="Question"),
            UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4()),
        ))
    assert error.value.status_code == 409
    assert error.value.detail == "empty_artifact_scope"


def test_document_share_list_scopes_owner_and_hides_tokens():
    owner = UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4())
    share_id, presentation_id = uuid.uuid4(), uuid.uuid4()
    expires = datetime(2027, 1, 1, tzinfo=UTC)
    db = FakeSession([FakeResult(rows=[
        (SimpleNamespace(id=share_id, expires_at=expires), SimpleNamespace(id=presentation_id))
    ])])
    response = Response()
    result = run_sync(workflows.list_document_shares(
        uuid.uuid4(), uuid.uuid4(), response, owner, db
    ))
    query = str(db.statements[0])
    assert "knowledge_artifacts.owner_id" in query
    assert "presentations.owner_id" in query
    assert "presentation_shares.revoked_at IS NULL" in query
    assert result == [{"presentation_id": presentation_id, "share_id": share_id,
                       "expires_at": expires}]
    assert response.headers["cache-control"] == "private, no-store"


def test_upload_duplicate_does_not_write_to_storage(monkeypatch):
    user = UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4())

    @asynccontextmanager
    async def transaction(owner):
        yield FakeSession()

    async def duplicate(*args):
        raise HTTPException(409, "This file is already registered")

    async def unexpected_storage(*args):
        pytest.fail("duplicate must not be uploaded")

    monkeypatch.setattr(workflows, "storage_request", unexpected_storage)
    monkeypatch.setattr(workflows, "owner_transaction", transaction)
    monkeypatch.setattr(workflows, "reserve_upload", duplicate)
    with pytest.raises(HTTPException) as exc:
        run_sync(workflows.upload_resource(UploadRequest(), "example.pdf", user.auth_user_id))
    assert exc.value.status_code == 409


def test_upload_creates_owned_resource_after_storage(monkeypatch):
    user = UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4())
    calls = []
    operation = SimpleNamespace(id=uuid.uuid4(), storage_path=f"{user.auth_user_id}/file")
    now = datetime.now(UTC)

    @asynccontextmanager
    async def transaction(owner):
        calls.append(("begin", owner))
        yield FakeSession()
        calls.append(("commit", owner))

    async def reserve(*args):
        return operation

    async def finalize(*args):
        return Resource(
            id=uuid.uuid4(), owner_id=user.auth_user_id, kind="upload",
            submitted_url=None, title="example.pdf", metadata_json={},
            created_at=now, updated_at=now,
        )

    async def storage(*args):
        calls.append(args)

    monkeypatch.setattr(workflows, "storage_request", storage)
    monkeypatch.setattr(workflows, "owner_transaction", transaction)
    monkeypatch.setattr(workflows, "reserve_upload", reserve)
    monkeypatch.setattr(workflows, "finalize_upload", finalize)
    resource = run_sync(
        workflows.upload_resource(UploadRequest(), "example.pdf", user.auth_user_id)
    )
    assert resource.owner_id == user.auth_user_id
    assert resource.title == "example.pdf"
    assert calls[1][0] == "commit"
    assert calls[2][0] == "POST"
    assert calls[2][1].startswith(f"{user.auth_user_id}/")


@pytest.mark.parametrize("stored", [b"%PDF-1.7\nexample", b"different", None])
def test_upload_resolves_ambiguous_storage_result(monkeypatch, stored):
    owner_id = uuid.uuid4()
    operation = SimpleNamespace(id=uuid.uuid4(), storage_path=f"{owner_id}/file")
    calls = []
    now = datetime.now(UTC)

    @asynccontextmanager
    async def transaction(owner):
        yield FakeSession()

    async def reserve(*args):
        return operation

    async def finalize(*args):
        calls.append("finalized")
        return Resource(
            id=uuid.uuid4(), owner_id=owner_id, kind="upload", submitted_url=None,
            title="example.pdf", metadata_json={}, created_at=now, updated_at=now,
        )

    async def storage(method, *args):
        if method == "POST":
            raise HTTPException(502, "File storage request failed")
        assert method == "GET"
        return stored

    monkeypatch.setattr(workflows, "owner_transaction", transaction)
    monkeypatch.setattr(workflows, "reserve_upload", reserve)
    monkeypatch.setattr(workflows, "finalize_upload", finalize)
    monkeypatch.setattr(workflows, "storage_request", storage)
    if stored == b"%PDF-1.7\nexample":
        result = run_sync(workflows.upload_resource(UploadRequest(), "example.pdf", owner_id))
        assert result.owner_id == owner_id
        assert calls == ["finalized"]
    else:
        with pytest.raises(HTTPException) as exc:
            run_sync(workflows.upload_resource(UploadRequest(), "example.pdf", owner_id))
        assert exc.value.status_code == 502
        assert calls == []


def test_delete_unowned_resource_never_touches_storage(monkeypatch):
    user = UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4())

    @asynccontextmanager
    async def transaction(owner):
        yield FakeSession()

    async def not_found(*args):
        raise HTTPException(404, "Resource not found")

    async def unexpected_storage(*args):
        pytest.fail("unowned resource must not touch storage")

    monkeypatch.setattr(workflows, "storage_request", unexpected_storage)
    monkeypatch.setattr(workflows, "owner_transaction", transaction)
    monkeypatch.setattr(workflows, "prepare_deletion", not_found)
    with pytest.raises(HTTPException) as exc:
        run_sync(workflows.delete_resource(uuid.uuid4(), UploadRequest(), user.auth_user_id))
    assert exc.value.status_code == 404


def test_private_route_auth_dependency_rejects_missing_and_invalid_bearer_tokens(monkeypatch):
    with pytest.raises(HTTPException) as missing:
        auth.require_credentials(None)
    assert missing.value.status_code == 401

    def reject(token, settings):
        raise HTTPException(401, "Invalid authentication credentials")

    monkeypatch.setattr(auth, "verify_jwt", reject)

    async def inline_threadpool(function, *args):
        return function(*args)

    monkeypatch.setattr(auth, "run_in_threadpool", inline_threadpool)
    invalid_credentials = SimpleNamespace(scheme="Bearer", credentials="bad")
    with pytest.raises(HTTPException) as invalid:
        run_sync(auth.get_current_user(invalid_credentials, FakeSession(), None))
    assert invalid.value.status_code == 401


@pytest.mark.parametrize("requested_ids", [[], [uuid.uuid4(), uuid.uuid4()]])
def test_attachment_replace_supports_multiple_versions_and_detach_all(monkeypatch, requested_ids):
    user_id = uuid.uuid4()
    conversation = SimpleNamespace(id=uuid.uuid4(), owner_id=user_id, title="Chat")
    db = FakeSession(
        [FakeResult(scalar=conversation), FakeResult(scalars=requested_ids), FakeResult(rowcount=1)]
        if requested_ids
        else [FakeResult(scalar=conversation), FakeResult(rowcount=1)]
    )
    returned = ConversationRead(
        id=conversation.id,
        title="Chat",
        artifact_version_ids=requested_ids,
        messages=[],
    )

    async def get_after_replace(conversation_id, user, session):
        return returned

    monkeypatch.setattr(workflows, "get_conversation", get_after_replace)
    user = UserProfile(id=uuid.uuid4(), auth_user_id=user_id)
    result = run_sync(
        workflows.replace_conversation_attachments(
            conversation.id,
            ConversationAttachmentsUpdate(artifact_version_ids=requested_ids),
            user,
            db,
        )
    )

    assert result.artifact_version_ids == requested_ids
    assert {item.artifact_version_id for item in db.added_many} == set(requested_ids)


def test_attachment_replace_rejects_versions_not_owned_by_user(monkeypatch):
    user_id = uuid.uuid4()
    conversation = SimpleNamespace(id=uuid.uuid4(), owner_id=user_id, title="Chat")
    db = FakeSession([FakeResult(scalar=conversation), FakeResult(scalars=[])])
    user = UserProfile(id=uuid.uuid4(), auth_user_id=user_id)

    async def run():
        await workflows.replace_conversation_attachments(
            conversation.id,
            ConversationAttachmentsUpdate(artifact_version_ids=[uuid.uuid4()]),
            user,
            db,
        )

    with pytest.raises(HTTPException) as result:
        run_sync(run())
    assert result.value.status_code == 404
    assert not db.added_many
    assert user.auth_user_id in db.statements[1].compile().params.values()


@pytest.mark.parametrize(
    "target",
    ["resource", "artifact", "version", "conversation", "presentation", "revoke_share"],
)
def test_owner_scoped_reads_and_mutations_hide_other_users_records(target):
    user = UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4())
    db = FakeSession([FakeResult(scalar=None)])
    resource_id, artifact_id, version_id, conversation_id, presentation_id, share_id = (
        uuid.uuid4() for _ in range(6)
    )

    async def run():
        if target == "resource":
            return await workflows.get_resource(resource_id, user, db)
        if target == "artifact":
            return await workflows.get_artifact(artifact_id, user, db)
        if target == "version":
            return await workflows.get_artifact_version(artifact_id, version_id, user, db)
        if target == "conversation":
            return await workflows.get_conversation(conversation_id, user, db)
        if target == "presentation":
            return await workflows.get_presentation(presentation_id, user, db)
        return await workflows.revoke_share(presentation_id, share_id, user, db)

    with pytest.raises(HTTPException) as result:
        run_sync(run())
    assert result.value.status_code == 404
    assert user.auth_user_id in db.statements[0].compile().params.values()


def test_resource_delete_returns_not_found_for_unowned_record(monkeypatch):
    user = UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4())

    @asynccontextmanager
    async def transaction(owner):
        yield FakeSession([FakeResult(), FakeResult()])

    monkeypatch.setattr(workflows, "owner_transaction", transaction)

    with pytest.raises(HTTPException) as result:
        run_sync(workflows.delete_resource(uuid.uuid4(), UploadRequest(), user.auth_user_id))
    assert result.value.status_code == 404


@pytest.mark.parametrize("storage_fails", [False, True])
def test_delete_commits_intent_before_storage(monkeypatch, storage_fails):
    owner = uuid.uuid4()
    operation = SimpleNamespace(
        id=uuid.uuid4(), storage_path=f"{owner}/file", status="pending"
    )
    events = []

    @asynccontextmanager
    async def transaction(user):
        events.append("begin")
        yield FakeSession()
        events.append("commit")

    async def prepare(*args):
        events.append("prepare")
        return operation

    async def storage(*args):
        assert events == ["begin", "prepare", "commit"]
        events.append("storage")
        if storage_fails:
            raise HTTPException(502, "Storage unavailable")

    async def complete(*args):
        events.append("complete")

    monkeypatch.setattr(workflows, "owner_transaction", transaction)
    monkeypatch.setattr(workflows, "prepare_deletion", prepare)
    monkeypatch.setattr(workflows, "storage_request", storage)
    monkeypatch.setattr(workflows, "complete_deletion", complete)
    run_sync(workflows.delete_resource(uuid.uuid4(), UploadRequest(), owner))
    if storage_fails:
        assert events == ["begin", "prepare", "commit", "storage"]
    else:
        assert events == ["begin", "prepare", "commit", "storage", "begin", "complete", "commit"]


def test_batch_registration_reports_created_and_same_paste_duplicate(monkeypatch):
    resource = Resource(
        id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        kind="url",
        submitted_url="https://example.com/",
        title=None,
        metadata_json={},
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db = FakeSession(
        [
            FakeResult(scalars=[]),
            FakeResult(scalar=resource.id),
            FakeResult(scalar=resource),
        ]
    )
    user = UserProfile(id=uuid.uuid4(), auth_user_id=resource.owner_id)
    probes = []

    async def probe(url):
        probes.append(url)

    monkeypatch.setattr(workflows, "check_url_available", probe)
    result = run_sync(
        workflows.create_resources_batch(
            ResourceBatchCreate(text="https://example.com\nhttps://example.com/"),
            user,
            db,
        )
    )

    assert [item.status for item in result.results] == ["created", "duplicate_in_batch"]
    assert result.results[1].resource.id == resource.id
    assert probes == ["https://example.com/"]
    assert user.auth_user_id in db.statements[0].compile().params.values()


def test_batch_registration_saves_the_title_returned_by_the_probe(monkeypatch):
    owner_id = uuid.uuid4()
    resource = Resource(
        id=uuid.uuid4(), owner_id=owner_id, kind="url", submitted_url="https://example.com/",
        title="Article title", metadata_json={}, created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db = FakeSession([
        FakeResult(scalars=[]), FakeResult(scalar=resource.id), FakeResult(scalar=resource)
    ])
    user = UserProfile(id=uuid.uuid4(), auth_user_id=owner_id)

    async def probe(url):
        return "Article title"

    monkeypatch.setattr(workflows, "check_url_available", probe)
    result = run_sync(workflows.create_resources_batch(
        ResourceBatchCreate(text="https://example.com"), user, db
    ))
    assert db.statements[1].compile().params["title"] == "Article title"
    assert result.results[0].resource.title == "Article title"


@pytest.mark.parametrize("found_title", ["Indexed article", None])
def test_batch_registration_saves_challenged_url_with_unverified_status(monkeypatch, found_title):
    owner_id = uuid.uuid4()
    resource = Resource(
        id=uuid.uuid4(), owner_id=owner_id, kind="url", submitted_url="https://example.com/",
        title=found_title, metadata_json={}, created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db = FakeSession([
        FakeResult(scalars=[]), FakeResult(scalar=resource.id), FakeResult(scalar=resource)
    ])
    user = UserProfile(id=uuid.uuid4(), auth_user_id=owner_id)

    async def probe(url):
        raise ProbeFailure("site_challenge")

    async def search(url):
        return found_title

    monkeypatch.setattr(workflows, "check_url_available", probe)
    monkeypatch.setattr(workflows, "search_indexed_title", search)
    result = run_sync(workflows.create_resources_batch(
        ResourceBatchCreate(text="https://example.com"), user, db
    ))
    assert result.results[0].status == "created"
    assert result.results[0].error_code == "availability_unverified"
    assert result.results[0].resource.title == found_title


def test_refresh_title_rejects_unowned_resource_without_probing(monkeypatch):
    user = UserProfile(id=uuid.uuid4(), auth_user_id=uuid.uuid4())
    db = FakeSession([FakeResult(scalar=None)])

    async def unexpected_probe(url):
        pytest.fail("unowned URL was probed")

    monkeypatch.setattr(workflows, "check_url_available", unexpected_probe)
    with pytest.raises(HTTPException) as result:
        run_sync(workflows.refresh_resource_title(uuid.uuid4(), user, db))
    assert result.value.status_code == 404
    assert user.auth_user_id in db.statements[0].compile().params.values()


def test_refresh_title_uses_index_for_challenged_owned_url(monkeypatch):
    owner_id = uuid.uuid4()
    resource = Resource(
        id=uuid.uuid4(), owner_id=owner_id, kind="url", submitted_url="https://example.com/",
        title=None, metadata_json={}, created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
    )
    db = FakeSession([FakeResult(scalar=resource), FakeResult(scalar=resource)])
    user = UserProfile(id=uuid.uuid4(), auth_user_id=owner_id)

    async def probe(url):
        raise ProbeFailure("site_challenge")

    async def search(url):
        return "Indexed title"

    monkeypatch.setattr(workflows, "check_url_available", probe)
    monkeypatch.setattr(workflows, "search_indexed_title", search)
    run_sync(workflows.refresh_resource_title(resource.id, user, db))
    assert db.statements[1].compile().params["title"] == "Indexed title"
    assert owner_id in db.statements[1].compile().params.values()


def test_batch_registration_preserves_partial_results_and_original_line_numbers(monkeypatch):
    owner_id = uuid.uuid4()
    resource = Resource(
        id=uuid.uuid4(),
        owner_id=owner_id,
        kind="url",
        submitted_url="https://good.example/",
        title=None,
        metadata_json={},
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db = FakeSession(
        [FakeResult(scalars=[]), FakeResult(scalar=resource.id), FakeResult(scalar=resource)]
    )
    user = UserProfile(id=uuid.uuid4(), auth_user_id=owner_id)
    probes = []

    async def probe(url):
        probes.append(url)
        if "offline" in url:
            raise ProbeFailure("timeout")

    monkeypatch.setattr(workflows, "check_url_available", probe)
    result = run_sync(
        workflows.create_resources_batch(
            ResourceBatchCreate(text="\nhttps://good.example\nnot a URL\nhttps://offline.example\n"),
            user,
            db,
        )
    )

    assert [(item.line_number, item.status) for item in result.results] == [
        (2, "created"),
        (3, "invalid"),
        (4, "unavailable"),
    ]
    assert result.results[2].error_code == "timeout"
    assert len(probes) == 2
    assert all(owner_id in statement.compile().params.values() for statement in db.statements)


def test_batch_registration_returns_owned_duplicate_without_probe(monkeypatch):
    owner_id = uuid.uuid4()
    resource = Resource(
        id=uuid.uuid4(),
        owner_id=owner_id,
        kind="url",
        submitted_url="https://saved.example/",
        title=None,
        metadata_json={},
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db = FakeSession([FakeResult(scalars=[resource])])
    user = UserProfile(id=uuid.uuid4(), auth_user_id=owner_id)

    async def unexpected_probe(url):
        pytest.fail(f"already registered URL was probed: {url}")

    monkeypatch.setattr(workflows, "check_url_available", unexpected_probe)
    result = run_sync(
        workflows.create_resources_batch(
            ResourceBatchCreate(text="https://saved.example"),
            user,
            db,
        )
    )

    assert result.results[0].status == "already_exists"
    assert result.results[0].resource.id == resource.id
    assert len(db.statements) == 1
    assert owner_id in db.statements[0].compile().params.values()


def test_artifact_list_returns_latest_version_in_one_query():
    owner_id = uuid.uuid4()
    artifact_ids = [uuid.uuid4(), uuid.uuid4()]
    artifacts = [
        KnowledgeArtifact(
            id=artifact_id,
            owner_id=owner_id,
            title=f"Artifact {index}",
            lifecycle_status="active",
        )
        for index, artifact_id in enumerate(artifact_ids)
    ]
    versions = [
        ArtifactVersion(
            id=uuid.uuid4(),
            artifact_id=artifact.id,
            version_number=3,
            content={"revision": 3},
            created_at=datetime.now(UTC),
        )
        for artifact in artifacts
    ]
    db = FakeSession([FakeResult(rows=list(zip(artifacts, versions, strict=True)))])
    user = UserProfile(id=uuid.uuid4(), auth_user_id=owner_id)

    result = run_sync(workflows.list_artifacts(50, 0, user, db))

    assert len(db.statements) == 1
    assert [item.id for item in result] == artifact_ids
    assert [item.latest_version.version_number for item in result] == [3, 3]
    statement = str(db.statements[0])
    assert "row_number()" in statement
    assert "knowledge_artifacts.updated_at DESC" in statement


def test_public_share_returns_snapshot_only_and_disables_caching():
    db = FakeSession([FakeResult(scalar={"title": "Shared snapshot"})])
    response = Response()
    payload = run_sync(workflows.resolve_share("bearer-value", response, db))

    assert payload.model_dump() == {"snapshot": {"title": "Shared snapshot"}}
    assert response.headers["cache-control"] == (
        "private, no-store, no-cache, max-age=0, must-revalidate"
    )
    assert response.headers["surrogate-control"] == "no-store"
    params = db.statements[0].compile().params.values()
    assert hashlib.sha256(b"bearer-value").hexdigest() in params
    assert "bearer-value" not in params


def test_public_share_invalid_response_also_disables_caching():
    db = FakeSession([FakeResult(scalar=None)])
    response = Response()

    async def run():
        await workflows.resolve_share("invalid-token", response, db)

    with pytest.raises(HTTPException) as result:
        run_sync(run())
    assert result.value.status_code == 404
    assert response.headers["cache-control"].startswith("private, no-store")


def test_access_logs_redact_share_bearer_token_from_request_path():
    import logging

    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "server.py",
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1", "GET", "/api/v1/shares/private-token?x=y", "1.1", 200),
        None,
    )
    assert ShareTokenRedactionFilter().filter(record)
    assert record.args[2] == "/api/v1/shares/[REDACTED]"
