"""Run against the disposable migrated PostgreSQL database only."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest

psycopg = pytest.importorskip("psycopg")
from factory.idempotency import IdempotencyConflict, register_service

DSN = os.getenv("FACTORY_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="Disposable PostgreSQL test database required")


def test_concurrent_replay():
    suffix = uuid4().hex
    def register():
        with psycopg.connect(DSN) as connection:
            return register_service(connection, principal="test", key=suffix, name="service-" + suffix, owner="platform")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: register(), range(4)))
    assert len({item[0]["id"] for item in results}) == 1
    assert sum(not item[1] for item in results) == 1
    with psycopg.connect(DSN) as connection, pytest.raises(IdempotencyConflict):
        register_service(connection, principal="test", key=suffix, name="different-" + suffix, owner="platform")
