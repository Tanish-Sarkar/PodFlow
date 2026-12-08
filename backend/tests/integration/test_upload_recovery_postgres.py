"""Exercise upload intents against an explicitly disposable local PostgreSQL database."""

import asyncio
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from podflow.persistence.db.models.knowledge import Resource
from podflow.persistence.db.models.storage_operation import StorageOperation
from podflow.storage import reconcile
from podflow.storage.operations import (
    complete_deletion,
    finalize_upload,
    prepare_deletion,
    reserve_upload,
)

DATABASE_URL = os.getenv("PODFLOW_TEST_STORAGE_DATABASE_URL")


@pytest.mark.skipif(not DATABASE_URL, reason="Requires an explicitly disposable local database")
def test_concurrent_uploads_share_intent_and_finalize_once():
    assert urlsplit(DATABASE_URL).hostname in {"localhost", "127.0.0.1", "::1"}

    async def verify():
        engine = create_async_engine(DATABASE_URL)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        owner = uuid.uuid4()
        digest = "a" * 64

        async def scoped():
            session = sessions()
            await session.execute(text("SET LOCAL ROLE podflow_runtime"))
            await session.execute(
                text("SELECT set_config('app.user_id', :owner, true)"), {"owner": str(owner)}
            )
            return session

        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("INSERT INTO auth.users(id) VALUES (:id)"), {"id": owner}
                )

            async def reserve():
                async with await scoped() as session:
                    operation = await reserve_upload(session, owner, digest, 12)
                    await session.commit()
                    return operation.id, operation.storage_path

            first, second = await asyncio.gather(reserve(), reserve())
            assert first == second

            async def finalize():
                async with await scoped() as session:
                    resource = await finalize_upload(session, owner, first[0], digest, "file.md")
                    await session.commit()
                    return resource.id

            first_resource, second_resource = await asyncio.gather(finalize(), finalize())
            assert first_resource == second_resource
            async with await scoped() as session:
                resources = (await session.execute(select(Resource))).scalars().all()
                assert len(resources) == 1
                assert resources[0].metadata_json["storage_path"] == first[1]

            async def prepare_delete():
                async with await scoped() as session:
                    operation = await prepare_deletion(session, owner, first_resource)
                    await session.commit()
                    return operation.id, operation.storage_path

            first_delete, second_delete = await asyncio.gather(prepare_delete(), prepare_delete())
            assert first_delete == second_delete
            assert first_delete[1] == first[1]
            async with await scoped() as session:
                assert (await session.execute(select(Resource))).scalars().all() == []
                pending = (await session.execute(
                    select(StorageOperation).where(StorageOperation.id == first_delete[0])
                )).scalar_one()
                assert pending.status == "pending"
                await complete_deletion(session, owner, first_delete[0])
                await session.commit()

            shared_path = f"{owner}/shared"
            first_id, second_id = uuid.uuid4(), uuid.uuid4()
            async with await scoped() as session:
                session.add_all([
                    Resource(id=first_id, owner_id=owner, kind="upload", title="first.md",
                             metadata_json={"storage_path": shared_path}),
                    Resource(id=second_id, owner_id=owner, kind="upload", title="second.md",
                             metadata_json={"storage_path": shared_path}),
                ])
                await session.commit()
            async with await scoped() as session:
                assert await prepare_deletion(session, owner, first_id) is None
                await session.commit()
            async with await scoped() as session:
                remaining = (await session.execute(
                    select(Resource).where(Resource.id == second_id)
                )).scalar_one()
                assert remaining.metadata_json["storage_path"] == shared_path
                operation = await prepare_deletion(session, owner, second_id)
                assert operation.storage_path == shared_path
                await session.commit()
        finally:
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM public.resources WHERE owner_id=:id"), {"id": owner}
                )
                await connection.execute(text("DELETE FROM auth.users WHERE id=:id"), {"id": owner})
            await engine.dispose()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(verify())


@pytest.mark.skipif(not DATABASE_URL, reason="Requires an explicitly disposable local database")
def test_reconciler_skips_referenced_object(monkeypatch):
    assert urlsplit(DATABASE_URL).hostname in {"localhost", "127.0.0.1", "::1"}
    deleted = []

    async def remove(method, path, token):
        deleted.append(path)

    monkeypatch.setattr(reconcile, "storage_request", remove)

    async def verify():
        engine = create_async_engine(DATABASE_URL)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        owner = uuid.uuid4()
        old = datetime.now(UTC) - timedelta(hours=1)
        safe_path = f"{owner}/safe"
        referenced_path = f"{owner}/referenced"
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("INSERT INTO auth.users(id) VALUES (:id)"), {"id": owner}
                )
            async with sessions.begin() as session:
                session.add(Resource(
                    id=uuid.uuid4(), owner_id=owner, kind="upload", title="referenced.md",
                    metadata_json={"storage_path": referenced_path},
                ))
                session.add_all([
                    StorageOperation(
                        id=uuid.uuid4(), owner_id=owner, kind="delete", status="pending",
                        storage_path=path, created_at=old,
                    )
                    for path in [safe_path, referenced_path]
                ])
            async with sessions.begin() as session:
                counts = await reconcile.retry_pending_deletions(
                    session, "Bearer authorized", apply=True
                )
                assert counts["removed"] == 1
            assert deleted == [safe_path]
        finally:
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM public.resources WHERE owner_id=:id"), {"id": owner}
                )
                await connection.execute(text("DELETE FROM auth.users WHERE id=:id"), {"id": owner})
            await engine.dispose()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(verify())
