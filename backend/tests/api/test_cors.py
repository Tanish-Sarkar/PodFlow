from fastapi.testclient import TestClient

from podflow.api.app import create_app


def test_cors_allows_configured_frontend_and_rejects_other_origin(monkeypatch):
    monkeypatch.setenv("APP_URL", "http://localhost:3000")
    client = TestClient(create_app())
    headers = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    allowed = client.options("/api/v1/resources", headers={**headers, "Origin": "http://localhost:3000"})
    denied = client.options("/api/v1/resources", headers={**headers, "Origin": "https://other.example"})
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers
