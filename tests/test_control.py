from unittest.mock import MagicMock, Mock

import psycopg
from psycopg_pool import PoolTimeout
from factory.idempotency import IdempotencyConflict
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


PATH = "/api/v1/services"
PAYLOAD = {"name": "orders", "owner": "platform"}
TOKEN = "x" * 32


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("FACTORY_DATABASE_URL", raising=False)
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", TOKEN)
    with TestClient(app) as client:
        assert client.get("/readyz").status_code == 503
        app.state.pool = MagicMock()
        client.headers.update({"Authorization": "Bearer " + TOKEN, "Idempotency-Key": "k" * 16})
        yield client


def test_replay(client, monkeypatch):
    result = dict(PAYLOAD, id="123")
    register = Mock(side_effect=[(result, False), (result, True)])
    monkeypatch.setattr("factory.control.register_service", register)
    for expected in ("false", "true"):
        response = client.post(PATH, json=PAYLOAD)
        assert response.status_code == 201
        assert response.headers["Idempotency-Replayed"] == expected
        assert response.json() == result


@pytest.mark.parametrize("error,status,message", [
    (IdempotencyConflict, 409, "Idempotency key conflicts with an earlier request"),
    (psycopg.errors.UniqueViolation, 409, "Service name already registered"),
    (psycopg.Error, 503, "Database operation unavailable"),
    (PoolTimeout, 503, "Database operation unavailable"),
])
def test_database_error(client, monkeypatch, error, status, message):
    if error is PoolTimeout:
        app.state.pool.connection.side_effect = error
    else:
        monkeypatch.setattr("factory.control.register_service", Mock(side_effect=error))
    response = client.post(PATH, json=PAYLOAD)
    assert response.status_code == status
    assert response.json()["detail"] == message


@pytest.mark.parametrize("name", ["Invalid", "a" * 64, "two--parts"])
def test_bad_names(client, name):
    for field in PAYLOAD:
        assert client.post(PATH, json={**PAYLOAD, field: name}).status_code == 422


@pytest.mark.parametrize("key", [None, "short", "a" * 129, "!" * 16])
def test_bad_key(client, key):
    del client.headers["Idempotency-Key"]
    headers = {"Idempotency-Key": key} if key else {}
    assert client.post(PATH, json=PAYLOAD, headers=headers).status_code == 422


def test_wrong_token(client):
    headers = {"Authorization": "Bearer " + "y" * 32}
    assert client.post(PATH, json=PAYLOAD, headers=headers).status_code == 401


def test_readiness(client, monkeypatch):
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", "short")
    assert client.get("/readyz").status_code == 503
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", TOKEN)
    assert client.get("/readyz").status_code == 200
    connection = app.state.pool.connection.return_value.__enter__.return_value
    connection.cursor.return_value.__enter__.return_value.execute.side_effect = psycopg.Error
    assert client.get("/readyz").status_code == 503
