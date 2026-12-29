"""Integration tests against an explicitly designated disposable database."""
import os
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from factory.control import app
from factory.idempotency import cleanup_expired, register_service

RUNTIME = os.getenv("FACTORY_TEST_DATABASE_URL")
ADMIN = os.getenv("FACTORY_TEST_ADMIN_URL")
CLEANUP = os.getenv("FACTORY_TEST_CLEANUP_URL")
pytestmark = pytest.mark.skipif(not all((RUNTIME, ADMIN, CLEANUP)), reason="Disposable database roles required")


def test_restricted_roles():
    with psycopg.connect(RUNTIME, autocommit=True) as connection:
        for statement in ("CREATE TABLE unauthorized(id int)", "ALTER TABLE services ADD COLUMN unauthorized int",
                          "DROP TABLE services", "DELETE FROM services", "SELECT * FROM alembic_version",
                          "DELETE FROM idempotency_keys", "SELECT public.cleanup_expired_idempotency(1)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(statement)
    with psycopg.connect(CLEANUP, autocommit=True) as connection:
        for statement in ("SELECT * FROM services", "UPDATE idempotency_keys SET response=NULL", "DELETE FROM idempotency_keys", "SELECT * FROM idempotency_keys"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                connection.execute(statement)


def test_api_replay_conflict_expiry_cleanup(monkeypatch):
    monkeypatch.setenv("FACTORY_DATABASE_URL", RUNTIME)
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", "x" * 32)
    key = uuid4().hex
    headers = {"Authorization": "Bearer " + "x" * 32, "Idempotency-Key": key}
    payload = {"name": "svc-" + key, "owner": "platform"}
    with TestClient(app) as client:
        assert client.get("/readyz").status_code == 200
        first = client.post("/api/v1/services", json=payload, headers=headers)
        assert first.status_code == 201
        assert first.headers["Idempotency-Replayed"] == "false"
        again = client.post("/api/v1/services", json=payload, headers=headers)
        assert again.status_code == 201
        assert again.json() == first.json()
        assert again.headers["Idempotency-Replayed"] == "true"
        different = {"name": "other-" + key, "owner": "platform"}
        assert client.post("/api/v1/services", json=different, headers=headers).status_code == 409
        with psycopg.connect(ADMIN) as connection:
            connection.execute("UPDATE idempotency_keys SET expires_at=now()-interval '1 second' WHERE key=%s", (key,))
        renewed = client.post("/api/v1/services", json=different, headers=headers)
        assert renewed.status_code == 201
        assert renewed.json()["id"] != first.json()["id"]
        assert renewed.headers["Idempotency-Replayed"] == "false"
        with psycopg.connect(ADMIN) as connection:
            connection.execute("UPDATE idempotency_keys SET expires_at=now()-interval '1 second' WHERE key=%s", (key,))
        with psycopg.connect(CLEANUP) as connection:
            assert cleanup_expired(connection) >= 1
            assert cleanup_expired(connection) == 0
        with psycopg.connect(ADMIN) as connection:
            assert connection.execute("SELECT count(*) FROM idempotency_keys WHERE key=%s", (key,)).fetchone()[0] == 0
            assert connection.execute("SELECT count(*) FROM services WHERE name IN (%s,%s)", (payload["name"], different["name"])).fetchone()[0] == 2


@pytest.mark.parametrize("limit", [0, 1001])
def test_cleanup_bounds(limit):
    with psycopg.connect(CLEANUP) as connection, pytest.raises(ValueError):
        cleanup_expired(connection, limit)


def test_cleanup_preserves_live_keys_and_limits_batch():
    keys = [uuid4().hex for _ in range(3)]
    with psycopg.connect(RUNTIME) as runtime:
        for key in keys:
            register_service(runtime, principal="batch", key=key, name="svc-" + key, owner="platform")
    with psycopg.connect(ADMIN) as admin:
        admin.execute(
            "UPDATE idempotency_keys SET expires_at=now()-interval '1 hour' WHERE key=ANY(%s)",
            (keys[:2],),
        )
    with psycopg.connect(CLEANUP) as cleanup:
        assert cleanup_expired(cleanup, 1) == 1
        assert cleanup_expired(cleanup, 1000) == 1
    with psycopg.connect(ADMIN) as admin:
        remaining = admin.execute("SELECT key FROM idempotency_keys WHERE key=ANY(%s)", (keys,))
        assert remaining.fetchall() == [(keys[2],)]
