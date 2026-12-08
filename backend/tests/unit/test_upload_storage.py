import asyncio
import io
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from podflow.security import upload_storage
from podflow.security.upload_storage import validate_upload


@pytest.mark.parametrize(("name", "data"), [
    ("file.pdf", b"%PDF-1.7\n"),
    ("file.doc", bytes.fromhex("d0cf11e0a1b11ae1")),
    ("file.docx", b"PK\x03\x04data"),
    ("notes.md", b"# notes"),
])
def test_valid_upload_types(name, data):
    assert validate_upload(name, data)


@pytest.mark.parametrize(("name", "data"), [
    ("file.exe", b"content"), ("file.pdf", b"not pdf"),
    ("../file.md", b"text"), ("file.md", b"\xff"), ("file.md", b""),
])
def test_rejects_invalid_uploads(name, data):
    with pytest.raises(HTTPException):
        validate_upload(name, data)


def test_authenticated_storage_read_uses_private_endpoint(monkeypatch):
    observed = {}
    monkeypatch.setattr(upload_storage, "get_settings", lambda: SimpleNamespace(
        supabase_url="https://example.supabase.co",
        supabase_publishable_key=SecretStr("public-key"),
        supabase_anon_key=None,
    ))

    class Opener:
        def open(self, request, timeout):
            observed["url"] = request.full_url
            observed["authorization"] = request.get_header("Authorization")
            observed["timeout"] = timeout
            return io.BytesIO(b"private contents")

    monkeypatch.setattr(upload_storage, "build_opener", lambda *args: Opener())
    result = asyncio.run(upload_storage.storage_request(
        "GET", "owner/file", "Bearer verified-token"
    ))
    assert result == b"private contents"
    assert observed["url"].endswith("/object/authenticated/resource-files/owner/file")
    assert observed["authorization"] == "Bearer verified-token"
    assert observed["timeout"] == 30


def test_storage_read_treats_missing_or_denied_as_ambiguous(monkeypatch):
    monkeypatch.setattr(upload_storage, "get_settings", lambda: SimpleNamespace(
        supabase_url="https://example.supabase.co",
        supabase_publishable_key=SecretStr("public-key"),
        supabase_anon_key=None,
    ))

    class Opener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 404, "not found", {}, None)

    monkeypatch.setattr(upload_storage, "build_opener", lambda *args: Opener())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(upload_storage.storage_request("GET", "owner/file", "Bearer token"))
    assert exc.value.status_code == 502
