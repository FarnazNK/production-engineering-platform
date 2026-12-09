# Local control plane and data lifecycle

The optional PostgreSQL control plane requires no cloud account. Run from the repository root:

```sh
python scripts/local_secrets.py
docker compose up --build
```

Use a separate terminal, load the generated local credentials with `set -a; . ./.env; set +a`, then send a POST to http://127.0.0.1:8081/api/v1/services with Authorization: Bearer followed by the control token, an Idempotency-Key header (16–128 safe characters), and JSON containing name and owner. Keep credentials out of shell history and logs. Repeating the same key and payload returns the stored result; changing the payload returns 409.

The database is not published on a host port. This Compose setup uses a shared local database role and single operator token for a disposable environment. Production requires distinct migration/runtime roles, OIDC, authorization, secret rotation, TLS and database backups. Idempotency records are retained indefinitely in this version; define retention before public exposure.

Migrations are versioned in Alembic, executed separately before startup, and never automatically downgraded. Use expand/contract changes and bounded resumable backfills. Review migration SQL, lock duration and compatibility against representative data, verify a backup restore, then run the approved migration. No external side effects are protected by the current idempotency implementation.

For the integration tests use a disposable migrated PostgreSQL instance and explicitly set FACTORY_TEST_DATABASE_URL. Tests create rows; never point them at production.
