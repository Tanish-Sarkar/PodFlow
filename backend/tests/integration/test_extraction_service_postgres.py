"""Exercise extraction transactions only against an explicitly disposable local database."""

import asyncio
import hashlib
import io
import os
import sys
import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit

import pytest
from docx import Document
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from podflow.extraction import orchestration
from podflow.extraction.service import ExtractionError, complete_extraction, start_extraction
from podflow.persistence.db.models.knowledge import ProcessingRun, Resource, ResourceVersion
from tests.unit.test_pdf_parser import pdf_bytes

DATABASE_URL = os.getenv("PODFLOW_TEST_EXTRACTION_DATABASE_URL")


@pytest.mark.skipif(not DATABASE_URL, reason="Requires an explicitly disposable local database")
def test_concurrent_attempts_and_version_reuse():
    assert urlsplit(DATABASE_URL).hostname in {"localhost", "127.0.0.1", "::1"}

    async def verify():
        engine = create_async_engine(DATABASE_URL)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        owner, other, resource_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

        async def scoped_session():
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
                await connection.execute(
                    text("INSERT INTO public.resources(id,owner_id,kind,submitted_url) "
                         "VALUES (:id,:owner,'url','https://example.com/')"),
                    {"id": resource_id, "owner": owner},
                )

            async def start():
                async with await scoped_session() as session:
                    result = await start_extraction(session, owner, resource_id)
                    await session.commit()
                    return result.run.id, result.started

            first, second = await asyncio.gather(start(), start())
            assert first[0] == second[0]
            assert {first[1], second[1]} == {True, False}
            async with await scoped_session() as session:
                version = await complete_extraction(
                    session, owner, resource_id, first[0], "Original text",
                    {"parser": "test"}, "a" * 64, datetime.now(UTC),
                )
                version_id = version.id
                await session.commit()
            async with await scoped_session() as session:
                retry = await start_extraction(session, owner, resource_id, first[0])
                retry_id = retry.run.id
                await session.commit()
            async with await scoped_session() as session:
                version = await complete_extraction(
                    session, owner, resource_id, retry_id, "Original text",
                    {"parser": "test"}, "b" * 64, datetime.now(UTC),
                )
                assert version.id == version_id
                await session.commit()
            async with await scoped_session() as session:
                versions = (await session.execute(select(ResourceVersion))).scalars().all()
                assert len(versions) == 1
                with pytest.raises(ExtractionError, match="attempt_expired"):
                    await complete_extraction(
                        session, owner, resource_id, first[0], "Late result",
                        {}, "c" * 64, datetime.now(UTC),
                    )
            async with sessions() as session:
                await session.execute(text("SET LOCAL ROLE podflow_runtime"))
                await session.execute(
                    text("SELECT set_config('app.user_id', :owner, true)"), {"owner": str(other)}
                )
                assert (await session.execute(select(Resource))).scalars().all() == []
                assert (await session.execute(select(ProcessingRun))).scalars().all() == []
        finally:
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM public.resources WHERE id=:id"), {"id": resource_id}
                )
                await connection.execute(
                    text("DELETE FROM auth.users WHERE id=:id"), {"id": owner}
                )
            await engine.dispose()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(verify())


@pytest.mark.skipif(not DATABASE_URL, reason="Requires an explicitly disposable local database")
@pytest.mark.parametrize("source_type", ["markdown", "docx", "pdf"])
def test_upload_extraction_persists_text(monkeypatch, source_type):
    assert urlsplit(DATABASE_URL).hostname in {"localhost", "127.0.0.1", "::1"}
    filename = {"markdown": "notes.md", "docx": "notes.docx", "pdf": "notes.pdf"}[source_type]
    if source_type == "markdown":
        body = "# Heading\n\nRésumé\n".encode()
    elif source_type == "docx":
        document = Document()
        document.add_heading("Heading", level=1)
        document.add_paragraph("Résumé")
        output = io.BytesIO()
        document.save(output)
        body = output.getvalue()
    else:
        body = pdf_bytes(["First page", None, "Third page"])
    digest = hashlib.sha256(body).hexdigest()
    owner, resource_id = uuid.uuid4(), uuid.uuid4()

    async def read(method, path, authorization):
        assert method == "GET" and path == f"{owner}/file"
        return body

    monkeypatch.setattr(orchestration, "storage_request", read)

    async def verify():
        engine = create_async_engine(DATABASE_URL)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(orchestration, "async_session_maker", sessions)
        try:
            async with engine.begin() as connection:
                await connection.execute(
                    text("INSERT INTO auth.users(id) VALUES (:id)"), {"id": owner}
                )
                await connection.execute(
                    text("INSERT INTO public.resources(id,owner_id,kind,title,metadata) "
                         "VALUES (:id,:owner,'upload',:filename,"
                         "jsonb_build_object('storage_path',CAST(:path AS text),"
                         "'sha256',CAST(:digest AS text)))"),
                    {"id": resource_id, "owner": owner, "path": f"{owner}/file",
                     "digest": digest, "filename": filename},
                )
            async with sessions() as session:
                await session.execute(text("SET LOCAL ROLE podflow_runtime"))
                await session.execute(
                    text("SELECT set_config('app.user_id', :owner, true)"), {"owner": str(owner)}
                )
                attempt = await start_extraction(session, owner, resource_id)
                await session.commit()
            await orchestration.execute_extraction(
                owner, resource_id, attempt.run.id, None, storage_path=attempt.storage_path,
                source_name=attempt.source_name, source_hash=attempt.source_hash,
                authorization="Bearer test-token",
            )
            async with sessions() as session:
                await session.execute(text("SET LOCAL ROLE podflow_runtime"))
                await session.execute(
                    text("SELECT set_config('app.user_id', :owner, true)"), {"owner": str(owner)}
                )
                saved = (await session.execute(select(ResourceVersion))).scalar_one()
                if source_type == "markdown":
                    assert saved.extracted_text == body.decode()
                    assert saved.source_metadata["locators"][0]["end"] == 3
                elif source_type == "docx":
                    assert saved.extracted_text == "Heading\n\nRésumé"
                    assert saved.source_metadata["locators"][0]["style"] == "Heading 1"
                else:
                    assert [loc["page"] for loc in saved.source_metadata["locators"]] == [1, 3]
                    assert saved.source_metadata["textless_pages"] == [2]
        finally:
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM public.resources WHERE id=:id"), {"id": resource_id}
                )
                await connection.execute(
                    text("DELETE FROM auth.users WHERE id=:id"), {"id": owner}
                )
            await engine.dispose()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(verify())
