import pytest
from fastapi import HTTPException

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
