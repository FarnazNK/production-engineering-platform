# Local control plane and data lifecycle

```sh
python scripts/local_secrets.py
docker compose up --build
```

The local migration job uses the database owner to apply Alembic revisions and provision two restricted logins. The runtime login can select and insert services and select, insert and update idempotency records. The maintenance login can execute only the bounded expiry function, without direct table access. The function uses a fixed search path and rejects invalid batch sizes; public and runtime execution are denied. Neither can create tables, alter the schema, or read the migration version table. The runtime pool holds one to eight connections with bounded waits and database statement timeouts. GET /readyz checks token configuration and access to the expected schema; GET /healthz remains independent of the database.

POST /api/v1/services requires a bearer token and an Idempotency-Key (16–128 safe characters). Identical requests replay the stored result for 24 hours; conflicting payloads return 409. After expiry a key can be reused, but existing service-name uniqueness still applies. Hourly cleanup deletes up to 1,000 expired records per execution, skipping locked rows. Size the batch and frequency for actual traffic before production.

The database is not exposed on a host port. Keep local credentials in the ignored .env file. For an existing installation, retain the existing FACTORY_DB_PASSWORD and FACTORY_CONTROL_TOKEN and add fresh FACTORY_RUNTIME_PASSWORD and FACTORY_CLEANUP_PASSWORD values (32 or more random hexadecimal characters) to .env before recreating the Compose services. Do not delete the database volume. Back up before migrations.

The local owner is also the bootstrap administrator; production should use a dedicated migration owner, scoped provisioning identity, independently managed credentials, TLS and OIDC. Review expand/contract migration compatibility and lock times; destructive downgrades are disabled. No external side effects are protected by the current idempotency implementation.

Integration tests require a disposable migrated database and FACTORY_TEST_DATABASE_URL (runtime), FACTORY_TEST_ADMIN_URL (owner) and FACTORY_TEST_CLEANUP_URL (maintenance). Never target production.
