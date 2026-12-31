"""Add product content history and a team-wide selection, without backfilling or rewriting outputs."""

import sqlalchemy as sa
from alembic import op

revision = "e8b7f6123c40"
down_revision = "c52b6f017dec"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ac_sku", sa.Column("selected_task_id", sa.String(32)))
    op.add_column("ac_sku", sa.Column("selection_version", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "ac_content_history",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("tenant_id", sa.String(32), nullable=False),
        sa.Column("created_by", sa.String(32)),
        sa.Column("updated_by", sa.String(32)),
        sa.Column("create_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("update_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.SmallInteger(), nullable=False),
        sa.Column("sku_id", sa.String(32), nullable=False),
        sa.Column("task_id", sa.String(32), nullable=False),
        sa.Column("execution_id", sa.String(32), nullable=False),
        sa.Column("generation_round", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(16), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("asset_ids", sa.JSON(), nullable=False),
        sa.Column("review", sa.JSON()),
    )
    op.create_index("ix_ac_content_history_tenant_id", "ac_content_history", ["tenant_id"])
    op.create_index("ix_content_history_sku", "ac_content_history", ["tenant_id", "sku_id", "create_time"])


def downgrade() -> None:
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS(SELECT 1 FROM ac_content_history) OR EXISTS(SELECT 1 FROM ac_sku WHERE selection_version > 0)"
    )):
        raise RuntimeError("Content versions or selections exist. Preserve them before downgrading.")
    op.drop_table("ac_content_history")
    op.drop_column("ac_sku", "selection_version")
    op.drop_column("ac_sku", "selected_task_id")
