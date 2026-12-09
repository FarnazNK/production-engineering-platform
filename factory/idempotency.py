"""Transactional idempotency for PostgreSQL-backed service registration.

The business write and stored response share one transaction. The key is scoped
to the operation and authenticated caller; never use this store for external
side effects without a transactional outbox.
"""
import hashlib
import json
from uuid import uuid4


class IdempotencyConflict(Exception):
    pass


def register_service(connection, *, principal, key, name, owner):
    payload = json.dumps({"name": name, "owner": owner}, sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(payload.encode()).hexdigest()
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            """INSERT INTO idempotency_keys (principal, operation, key, fingerprint)
               VALUES (%s, 'register_service', %s, %s)
               ON CONFLICT DO NOTHING""",
            (principal, key, fingerprint),
        )
        cursor.execute(
            """SELECT fingerprint, response FROM idempotency_keys
               WHERE principal=%s AND operation='register_service' AND key=%s FOR UPDATE""",
            (principal, key),
        )
        stored, response = cursor.fetchone()
        if stored != fingerprint:
            raise IdempotencyConflict("Key already used with a different payload")
        if response is not None:
            return response, True
        result = {"id": str(uuid4()), "name": name, "owner": owner}
        cursor.execute(
            "INSERT INTO services (id, name, owner) VALUES (%s, %s, %s)",
            (result["id"], name, owner),
        )
        cursor.execute(
            """UPDATE idempotency_keys SET response=%s::jsonb
               WHERE principal=%s AND operation='register_service' AND key=%s""",
            (json.dumps(result), principal, key),
        )
        return result, False
