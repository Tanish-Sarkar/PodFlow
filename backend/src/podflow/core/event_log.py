"""Structured application events. Callers supply only safe operational metadata."""

import hashlib
import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import PurePath
from time import perf_counter
from traceback import walk_tb
from urllib.parse import urlsplit
from uuid import UUID, uuid4

logger = logging.getLogger("podflow.events")
_trace_id: ContextVar[str | None] = ContextVar("trace_id", default=None)
_actor_id: ContextVar[str | None] = ContextVar("actor_id", default=None)


def configure_event_logging(level: str) -> None:
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
    logger.setLevel(level)
    logger.propagate = False


@contextmanager
def request_trace() -> Iterator[str]:
    trace_id = uuid4().hex
    trace_token = _trace_id.set(trace_id)
    actor_token = _actor_id.set(None)
    try:
        yield trace_id
    finally:
        _actor_id.reset(actor_token)
        _trace_id.reset(trace_token)


def trace_actor(user_id: UUID) -> None:
    _actor_id.set(hashlib.sha256(user_id.bytes).hexdigest()[:16])


def url_fields(url: str) -> dict[str, str | None]:
    try:
        host = urlsplit(url).hostname
    except ValueError:
        host = None
    digest = hashlib.sha256(url.encode(errors="surrogatepass")).hexdigest()[:16]
    return {"host": host, "target_id": digest}


def event(name: str, *, level: int = logging.INFO, **data) -> None:
    if not logger.isEnabledFor(level):
        return
    fields = {
        "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "level": logging.getLevelName(level),
        "event": name,
        "trace_id": _trace_id.get(),
        "actor_id": _actor_id.get(),
        "data": data,
    }
    logger.log(level, json.dumps(fields, default=str))


def failure(name: str, error: Exception, *, level: int = logging.WARNING, **data) -> None:
    # Exception strings, local variables and source lines can contain private input.
    frames = [
        {
            "file": PurePath(frame.f_code.co_filename).name,
            "line": line,
            "function": frame.f_code.co_name,
        }
        for frame, line in walk_tb(error.__traceback__)
    ]
    event(name, level=level, error_type=type(error).__name__, traceback=frames[-20:], **data)


@contextmanager
def step(name: str, *, level: int = logging.DEBUG, **data) -> Iterator[dict]:
    start = perf_counter()
    event(f"{name}.started", level=level, **data)
    try:
        yield data
    except Exception as exc:
        failure(f"{name}.failed", exc, elapsed_ms=round((perf_counter() - start) * 1000, 1), **data)
        raise
    else:
        event(
            f"{name}.completed", level=level,
            elapsed_ms=round((perf_counter() - start) * 1000, 1), **data,
        )
