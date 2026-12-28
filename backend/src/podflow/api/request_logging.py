"""Correlate application events with the HTTP request that produced them."""

import logging
from time import perf_counter

from starlette.datastructures import MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from podflow.core.event_log import event, failure, request_trace

TRACE_HEADER = "X-Trace-ID"


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = perf_counter()
        status_code = 500
        response_started = False
        with request_trace() as trace_id:
            event("http.request.started", level=logging.DEBUG, method=scope["method"])

            async def traced_send(message: Message) -> None:
                nonlocal status_code, response_started
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                    MutableHeaders(scope=message)[TRACE_HEADER] = trace_id
                    response_started = True
                await send(message)

            try:
                await self.app(scope, receive, traced_send)
            except Exception as exc:
                failure("http.request.error", exc, level=logging.ERROR)
                if response_started:
                    raise RuntimeError("HTTP response interrupted") from None
                await PlainTextResponse("Internal Server Error", status_code=500)(
                    scope, receive, traced_send
                )
            finally:
                route = getattr(scope.get("route"), "path", None)
                level = logging.INFO
                if status_code >= 500:
                    level = logging.ERROR
                elif status_code >= 400:
                    level = logging.WARNING
                event(
                    "http.request.completed", method=scope["method"], route=route,
                    status_code=status_code, elapsed_ms=round((perf_counter() - started) * 1000, 1),
                    level=level,
                )
