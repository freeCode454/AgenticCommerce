"""Keep existing Amazon choices and allow independent selections for other channels."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "f2d67c28cb91"
down_revision = "e8b7f6123c40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ac_sku", sa.Column(
        "channel_tasks", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb"),
    ))


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM ac_sku WHERE channel_tasks <> '{}'::jsonb)")):
        raise RuntimeError("Preserve channel selections before downgrading.")
    op.drop_column("ac_sku", "channel_tasks")
