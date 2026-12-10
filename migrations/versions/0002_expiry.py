"""Add a bounded idempotency retention window."""
from alembic import op
import sqlalchemy as sa

revision = "0002_expiry"
down_revision = "0001_registration"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("idempotency_keys", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE idempotency_keys SET expires_at = created_at + interval '24 hours'")
    op.alter_column("idempotency_keys", "expires_at", nullable=False,
                    server_default=sa.text("now() + interval '24 hours'"))
    op.create_index("ix_idempotency_expiry", "idempotency_keys", ["expires_at"])


def downgrade():
    raise RuntimeError("Use a reviewed forward migration or verified restore")
