"""Provision separate restricted login roles after migrations (local administrator only)."""
import os
import psycopg
from psycopg import sql


def provision(connection, runtime_password, cleanup_password):
    with connection.transaction(), connection.cursor() as cursor:
        for role, password in (("factory_runtime", runtime_password), ("factory_cleanup", cleanup_password)):
            if len(password) < 32:
                raise ValueError("Role passwords must be at least 32 characters")
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,))
            verb = sql.SQL("ALTER ROLE") if cursor.fetchone() else sql.SQL("CREATE ROLE")
            cursor.execute(sql.SQL("{} {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}").format(
                verb, sql.Identifier(role), sql.Literal(password)))
        cursor.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        cursor.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM factory_runtime, factory_cleanup")
        cursor.execute("GRANT USAGE ON SCHEMA public TO factory_runtime, factory_cleanup")
        cursor.execute("GRANT SELECT, INSERT ON services TO factory_runtime")
        cursor.execute("GRANT SELECT, INSERT, UPDATE ON idempotency_keys TO factory_runtime")
        cursor.execute("GRANT EXECUTE ON FUNCTION public.cleanup_expired_idempotency(integer) TO factory_cleanup")
        cursor.execute("REVOKE ALL ON FUNCTION public.cleanup_expired_idempotency(integer) FROM factory_runtime")
        # Neither restricted role owns tables or has access to Alembic's version table.


def main():
    with psycopg.connect(os.environ["FACTORY_DATABASE_URL"], connect_timeout=5) as connection:
        provision(connection, os.environ["FACTORY_RUNTIME_PASSWORD"], os.environ["FACTORY_CLEANUP_PASSWORD"])


if __name__ == "__main__":
    main()
