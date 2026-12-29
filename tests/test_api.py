import pytest
from fastapi.testclient import TestClient
from factory.api import create_app


def test_probes_and_metrics():
    app = create_app()
    assert TestClient(app).get("/readyz").status_code == 503
    with TestClient(app) as client:
        for path in ("/healthz", "/readyz", "/api/v1/ping"):
            assert client.get(path).status_code == 200
        assert client.get("/api/missing").status_code == 404
        metrics = client.get("/metrics").text
        assert 'factory_requests_total{route="/api/v1/ping",status="200"} 1.0' in metrics
        assert 'factory_requests_total{route="unmatched",status="404"} 1.0' in metrics
        assert "/api/missing" not in metrics
        assert 'factory_request_duration_seconds_count{route="/api/v1/ping",status="200"} 1.0' in metrics
    assert not app.state.ready


def test_error_is_counted():
    app = create_app()

    @app.get("/api/failing")
    def failing():
        raise RuntimeError("controlled failure")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/api/failing").status_code == 500
        assert 'factory_errors_total{route="/api/failing",status="500"} 1.0' in client.get("/metrics").text


def test_version(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_VERSION", "test-release")
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/ping").json()["version"] == "test-release"
        assert client.get("/api/ping").json() == client.get("/api/v1/ping").json()


def test_readiness_fails_during_drain(tmp_path):
    drain_file = tmp_path / "draining"
    app = create_app(drain_file)
    with TestClient(app) as client:
        assert client.get("/readyz").status_code == 200
        drain_file.touch()
        assert client.get("/readyz").status_code == 503
        assert client.get("/healthz").status_code == 200
        assert client.get("/api/v1/ping").status_code == 200
    with TestClient(app) as client:
        assert not drain_file.exists()
        assert client.get("/readyz").status_code == 200
