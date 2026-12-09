import pytest
from fastapi.testclient import TestClient

pytest.importorskip("psycopg")
from factory.control import app


def test_authentication_fails_closed(monkeypatch):
    monkeypatch.delenv("FACTORY_CONTROL_TOKEN", raising=False)
    client = TestClient(app)
    payload = {"name": "orders", "owner": "platform"}
    headers = {"Idempotency-Key": "test-key-1234567890"}
    assert client.post("/api/v1/services", json=payload, headers=headers).status_code == 503
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", "x" * 32)
    assert client.post("/api/v1/services", json=payload, headers=headers).status_code == 401
    headers["Authorization"] = "Bearer " + "x" * 32
    monkeypatch.delenv("FACTORY_DATABASE_URL", raising=False)
    assert client.post("/api/v1/services", json=payload, headers=headers).status_code == 503
