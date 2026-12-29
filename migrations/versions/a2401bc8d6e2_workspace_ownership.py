"""Workspace invitations, session revocation and shared SKU responsibility."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "a2401bc8d6e2"
down_revision = "f18b62a0dc45"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Stop on ambiguous identities or duplicate live products. Never merge business records.
    live = sa.text("is_deleted = 0")
    op.create_index("uq_current_user_email", "ac_user", [sa.text("lower(btrim(email))")],
                    unique=True, postgresql_where=live)
    op.create_index("uq_live_sku_code", "ac_sku", ["tenant_id", "code"],
                    unique=True, postgresql_where=live)
    op.add_column("ac_user", sa.Column("invite_digest", sa.String(64)))
    op.add_column("ac_user", sa.Column("invite_expires_at", sa.DateTime(timezone=True)))
    op.add_column("ac_user", sa.Column("session_version", sa.Integer(), server_default="0", nullable=False))
    op.add_column("ac_sku", sa.Column("assignee_ids", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.execute("""
        UPDATE ac_sku s SET assignee_ids = COALESCE((
            SELECT jsonb_build_array(u.id) FROM ac_user u
            WHERE u.tenant_id = s.tenant_id AND u.status = 'active' AND u.is_deleted = 0
              AND (u.id = s.created_by OR u.role = 'admin')
            ORDER BY (u.id = s.created_by) DESC NULLS LAST, u.create_time, u.id LIMIT 1
        ), '[]'::jsonb) WHERE s.is_deleted = 0
    """)
    op.create_index("ix_sku_assignees", "ac_sku", ["assignee_ids"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_sku_assignees", table_name="ac_sku")
    op.drop_column("ac_sku", "assignee_ids")
    for field in ("session_version", "invite_expires_at", "invite_digest"):
        op.drop_column("ac_user", field)
    op.drop_index("uq_live_sku_code", table_name="ac_sku")
    op.drop_index("uq_current_user_email", table_name="ac_user")
