"""Private Storage operations using the verified user's bearer token."""

import asyncio
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from fastapi import HTTPException

from podflow.core.config import get_settings
from podflow.core.event_log import step


def validate_upload(filename: str, data: bytes) -> str:
    extension = filename.rsplit(".", 1)[-1].lower()
    types = {"pdf": "application/pdf", "doc": "application/msword",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             "md": "text/markdown", "markdown": "text/markdown"}
    if not data or extension not in types or any(c in filename for c in "/\\\x00"):
        raise HTTPException(422, "Invalid file")
    if extension == "pdf" and not data.startswith(b"%PDF-"):
        raise HTTPException(422, "Invalid PDF file")
    if extension == "doc" and not data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise HTTPException(422, "Invalid DOC file")
    if extension == "docx" and not data.startswith(b"PK\x03\x04"):
        raise HTTPException(422, "Invalid DOCX file")
    if extension in {"md", "markdown"}:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(422, "Markdown must be UTF-8") from exc
    return types[extension]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class StorageRemovalUnconfirmed(HTTPException):
    """The provider returned an empty deletion result."""

    def __init__(self):
        super().__init__(502, "File was not removed from storage")


async def storage_request(method: str, path: str, authorization: str,
                          data: bytes | None = None, content_type: str = "") -> bytes | None:
    settings = get_settings()
    key = settings.supabase_publishable_key or settings.supabase_anon_key
    base = settings.supabase_url or ""
    parsed = urlsplit(base)
    if (not key or not parsed.hostname or parsed.username or parsed.password or parsed.query
        or parsed.fragment or parsed.path not in ("", "/") or
        (parsed.scheme != "https" and not (parsed.scheme == "http" and
         parsed.hostname in {"localhost", "127.0.0.1", "::1"}))):
        raise HTTPException(503, "File storage is not configured")
    url = base.rstrip("/") + "/storage/v1/object/resource-files/" + quote(path, safe="/")
    headers = {"apikey": key.get_secret_value(), "Authorization": authorization}
    if method == "GET":
        url = base.rstrip("/") + "/storage/v1/object/authenticated/resource-files/" + quote(
            path, safe="/"
        )
        headers["Cache-Control"] = "no-cache"
    if method == "DELETE":
        url = base.rstrip("/") + "/storage/v1/object/resource-files"
        data = json.dumps({"prefixes": [path]}).encode()
        content_type = "application/json"
    if content_type:
        headers["Content-Type"] = content_type
    request = Request(url, data=data, headers=headers, method=method)
    def send() -> bytes | None:
        try:
            opener = build_opener(ProxyHandler({}), _NoRedirect())
            with opener.open(request, timeout=30) as response:
                log["upstream_status_code"] = getattr(response, "status", None)
                if method == "GET":
                    content = response.read(10 * 1024 * 1024 + 1)
                    if len(content) > 10 * 1024 * 1024:
                        raise HTTPException(502, "Stored file exceeds the size limit")
                    return content
                if method == "DELETE":
                    removed = json.load(response)
                    if removed == []:
                        raise StorageRemovalUnconfirmed()
                    if not isinstance(removed, list):
                        raise HTTPException(502, "File was not removed from storage")
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise HTTPException(502, "File storage request failed") from exc
        return None
    with step("storage.request", level=logging.INFO, method=method, bucket="resource-files") as log:
        try:
            result = await asyncio.to_thread(send)
        except HTTPException as exc:
            log["status_code"] = exc.status_code
            if isinstance(exc.__cause__, HTTPError):
                log["upstream_status_code"] = exc.__cause__.code
            raise
        log["response_bytes"] = len(result) if result is not None else None
        return result
