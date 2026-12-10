"""Expose bounded expiry maintenance without granting table update privileges."""
from alembic import op

revision = "0003_cleanup_function"
down_revision = "0002_expiry"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION public.cleanup_expired_idempotency(batch_size integer)
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        AS $$
        DECLARE removed integer;
        BEGIN
            IF batch_size IS NULL OR batch_size NOT BETWEEN 1 AND 1000 THEN
                RAISE EXCEPTION 'Invalid cleanup batch size' USING ERRCODE = '22023';
            END IF;
            WITH expired AS (
                SELECT principal, operation, key
                FROM public.idempotency_keys
                WHERE expires_at <= clock_timestamp()
                ORDER BY expires_at
                LIMIT batch_size FOR UPDATE SKIP LOCKED
            )
            DELETE FROM public.idempotency_keys AS i USING expired AS e
            WHERE (i.principal, i.operation, i.key) = (e.principal, e.operation, e.key);
            GET DIAGNOSTICS removed = ROW_COUNT;
            RETURN removed;
        END;
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION public.cleanup_expired_idempotency(integer) FROM PUBLIC")


def downgrade():
    raise RuntimeError("Use a reviewed forward migration or verified restore")
