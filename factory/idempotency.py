"""Transactional registration and time-limited idempotency."""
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
            """INSERT INTO idempotency_keys (principal, operation, key, fingerprint, expires_at)
               VALUES (%s, 'register_service', %s, %s, clock_timestamp() + interval '24 hours')
               ON CONFLICT (principal, operation, key) DO UPDATE
               SET fingerprint=EXCLUDED.fingerprint, response=NULL,
                   created_at=clock_timestamp(), expires_at=clock_timestamp() + interval '24 hours'
               WHERE idempotency_keys.expires_at <= clock_timestamp()
               RETURNING fingerprint""",
            (principal, key, fingerprint),
        )
        # ON CONFLICT locks the existing row until this transaction ends.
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
        cursor.execute("INSERT INTO services (id, name, owner) VALUES (%s, %s, %s)",
                       (result["id"], name, owner))
        cursor.execute(
            """UPDATE idempotency_keys SET response=%s::jsonb
               WHERE principal=%s AND operation='register_service' AND key=%s""",
            (json.dumps(result), principal, key),
        )
        return result, False


def cleanup_expired(connection, limit=1000):
    if not 1 <= limit <= 1000:
        raise ValueError("Cleanup batch must be between 1 and 1000")
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            """WITH expired AS (
                 SELECT principal, operation, key FROM idempotency_keys
                 WHERE expires_at <= clock_timestamp() ORDER BY expires_at
                 LIMIT %s FOR UPDATE SKIP LOCKED
               )
               DELETE FROM idempotency_keys AS i USING expired AS e
               WHERE (i.principal, i.operation, i.key) = (e.principal, e.operation, e.key)""",
            (limit,),
        )
        return cursor.rowcount
