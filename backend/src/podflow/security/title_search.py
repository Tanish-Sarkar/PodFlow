"""Optional indexed title lookup for pages that require browser verification."""

import asyncio
import base64
import html
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from podflow.core.config import get_settings
from podflow.core.event_log import step, url_fields

_MAX_RESPONSE_BYTES = 262_144


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _page_identity(value: str) -> tuple[str, str, str] | None:
    try:
        parts = urlsplit(value)
        if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username
                or parts.password or parts.query
                or parts.port not in {None, 443 if parts.scheme == "https" else 80}):
            return None
        return parts.scheme.lower(), parts.hostname.lower().rstrip("."), parts.path or "/"
    except ValueError:
        return None


def _extract_title(payload: object, requested_url: str) -> str | None:
    identity = _page_identity(requested_url)
    if identity is None or not isinstance(payload, dict):
        return None
    results = payload.get("results")
    if not isinstance(results, list):
        return None
    for item in results[:10]:
        if not isinstance(item, dict):
            continue
        url, title = item.get("url"), item.get("title")
        if isinstance(url, str) and isinstance(title, str) and _page_identity(url) == identity:
            clean = " ".join(html.unescape(title).split())
            return clean[:500] or None
    return None


def _lookup_sync(url: str, endpoint: str, username: str | None, password: str | None) -> str | None:
    identity = _page_identity(url)
    if identity is None:
        return None
    # Search only the public origin and path: never send query parameters or fragments.
    search_url = urlunsplit((identity[0], identity[1], identity[2], "", ""))
    try:
        service = urlsplit(endpoint)
        if (
            service.scheme not in {"http", "https"} or not service.hostname
            or service.username or service.password or service.query or service.fragment
            or (
                service.scheme == "http"
                and service.hostname not in {"localhost", "127.0.0.1", "::1"}
            )
            or bool(username) != bool(password)
        ):
            return None
    except ValueError:
        return None
    search_endpoint = endpoint.rstrip("/") + "/search"
    query = urlencode({"q": search_url, "format": "json"}).encode("utf-8")
    headers = {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}
    # Free ngrok endpoints otherwise return an HTML interstitial to some clients.
    if (service.hostname or "").endswith((".ngrok-free.app", ".ngrok-free.dev", ".ngrok.app")):
        headers["ngrok-skip-browser-warning"] = "true"
    if username and password:
        credentials = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
        headers["Authorization"] = f"Basic {credentials}"
    request = Request(
        search_endpoint,
        data=query,
        headers=headers,
    )
    try:
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        with opener.open(request, timeout=3) as response:
            if response.geturl().split("?", 1)[0] != search_endpoint:
                return None
            data = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(data) > _MAX_RESPONSE_BYTES:
            return None
        return _extract_title(json.loads(data), search_url)
    except (HTTPError, URLError, TimeoutError, ValueError, OSError):
        return None


async def search_indexed_title(url: str) -> str | None:
    settings = get_settings()
    if not settings.searxng_url:
        return None
    password = settings.searxng_password
    with step("source.title_lookup", provider="searxng", **url_fields(url)) as fields:
        result = await asyncio.to_thread(
            _lookup_sync, url, settings.searxng_url, settings.searxng_username,
            password.get_secret_value() if password else None,
        )
        fields["title_found"] = result is not None
        return result
