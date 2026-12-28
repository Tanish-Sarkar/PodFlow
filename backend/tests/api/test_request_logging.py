import io
import json
import logging
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from podflow.api.app import create_app
from podflow.core.event_log import event, logger, trace_actor
from podflow.security import resource_probe


@pytest.fixture
def captured_events(monkeypatch):
    output = io.StringIO()
    monkeypatch.setattr(logger, "handlers", [logging.StreamHandler(output)])
    monkeypatch.setattr(logger, "level", logger.level)
    monkeypatch.setattr(logger, "propagate", logger.propagate)
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    return output


def test_trace_connects_probe_and_request_without_logging_urls(monkeypatch, captured_events):
    app = create_app()
    user_id = UUID("08dbe158-d24f-4b1a-a9ef-c782608819bd")

    async def probe(_url):
        return 200, None, "private page title"

    monkeypatch.setattr(resource_probe, "_request_once", probe)

    @app.get("/probe/{resource_id}")
    async def probe_resource(resource_id: str):
        trace_actor(user_id)
        await resource_probe.check_url_available("https://example.com/private/path?key=secret")
        event("test.probe.finished")
        return {"ok": bool(resource_id)}

    with TestClient(app) as client:
        first = client.get("/probe/private-resource-id?token=private-token")
        second = client.get("/api/v1/health/live")

    record_text = captured_events.getvalue()
    records = [json.loads(line) for line in record_text.splitlines()]
    trace = first.headers["X-Trace-ID"]
    assert trace != second.headers["X-Trace-ID"]
    probe_result = next(record for record in records if record["event"] == "source.probe.completed")
    assert probe_result["trace_id"] == trace
    assert probe_result["data"]["status_code"] == 200
    assert probe_result["data"]["host"] == "example.com"
    assert probe_result["actor_id"]
    requests = [record for record in records if record["event"] == "http.request.completed"]
    assert requests[0]["data"]["route"] == "/probe/{resource_id}"
    assert requests[0]["actor_id"] == probe_result["actor_id"]
    assert requests[1]["actor_id"] is None
    assert all(value not in record_text for value in (
        str(user_id), "private/path", "key=secret", "private page title",
        "private-resource-id", "private-token",
    ))


def test_server_error_exposes_trace_id_and_logs_only_sanitized_frames(captured_events):
    app = create_app()

    @app.get("/broken")
    async def broken_route():
        raise RuntimeError("private exception text")

    with TestClient(app) as client:
        response = client.get("/broken")

    assert response.status_code == 500
    record_text = captured_events.getvalue()
    records = [json.loads(line) for line in record_text.splitlines()]
    error = next(record for record in records if record["event"] == "http.request.error")
    assert error["trace_id"] == response.headers["X-Trace-ID"]
    assert error["data"]["error_type"] == "RuntimeError"
    assert any(frame["function"] == "broken_route" for frame in error["data"]["traceback"])
    assert "private exception text" not in record_text
    assert "private exception text" not in response.text
