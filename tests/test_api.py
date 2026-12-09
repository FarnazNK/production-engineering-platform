import pytest
from fastapi.testclient import TestClient
from factory.api import create_app


def test_probes_and_metrics():
    with TestClient(create_app()) as client:
        for path in ("/healthz", "/readyz", "/api/v1/ping"):
            assert client.get(path).status_code == 200
        assert client.get("/api/missing").status_code == 404
        metrics = client.get("/metrics").text
        assert "factory_requests_total 2.0" in metrics
        assert "factory_errors_total 0.0" in metrics
        assert "factory_request_duration_seconds_count 2.0" in metrics


def test_error_is_counted():
    app = create_app()

    @app.get("/api/failing")
    def failing():
        raise RuntimeError("controlled failure")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/api/failing").status_code == 500
        assert "factory_errors_total 1.0" in client.get("/metrics").text


def test_version(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_VERSION", "test-release")
    client = TestClient(create_app())
    assert client.get("/api/v1/ping").json()["version"] == "test-release"
    assert client.get("/api/ping").json() == client.get("/api/v1/ping").json()
