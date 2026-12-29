"""Separate each member's model choices from company defaults."""

import sqlalchemy as sa
from alembic import op

revision = "c52b6f017dec"
down_revision = "a2401bc8d6e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ac_provider", sa.Column("owner_id", sa.String(32), nullable=True))
    op.create_index("ix_ac_provider_owner_id", "ac_provider", ["owner_id"])


def downgrade() -> None:
    # Old clients would treat private credentials as shared company credentials.
    if op.get_bind().scalar(sa.text("SELECT 1 FROM ac_provider WHERE owner_id IS NOT NULL LIMIT 1")):
        raise RuntimeError("Archive and remove personal providers before downgrading.")
    op.drop_index("ix_ac_provider_owner_id", table_name="ac_provider")
    op.drop_column("ac_provider", "owner_id")
