import pytest
from fastapi.testclient import TestClient
from factory.control import app


def test_authentication_fails_closed(monkeypatch):
    monkeypatch.delenv("FACTORY_CONTROL_TOKEN", raising=False)
    monkeypatch.delenv("FACTORY_DATABASE_URL", raising=False)
    payload = {"name": "orders", "owner": "platform"}
    headers = {"Idempotency-Key": "test-key-1234567890"}
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503
        assert client.post("/api/v1/services", json=payload, headers=headers).status_code == 503
        monkeypatch.setenv("FACTORY_CONTROL_TOKEN", "x" * 32)
        assert client.post("/api/v1/services", json=payload, headers=headers).status_code == 401
        headers["Authorization"] = "Bearer " + "x" * 32
        assert client.post("/api/v1/services", json=payload, headers=headers).status_code == 503
