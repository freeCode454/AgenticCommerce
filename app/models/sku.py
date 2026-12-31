from sqlalchemy import JSON, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import AuditMixin, Base


class Sku(Base, AuditMixin):
    __tablename__ = "ac_sku"
    __table_args__ = (
        Index("ix_sku_assignees", "assignee_ids", postgresql_using="gin"),
        Index("uq_live_sku_code", "tenant_id", "code", unique=True, postgresql_where=text("is_deleted = 0")),
    )
    assignee_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    specs: Mapped[dict] = mapped_column(JSON, default=dict)
    description: Mapped[str] = mapped_column(String(1024), nullable=True)
    images: Mapped[list] = mapped_column(JSON, default=list)
    selected_task_id: Mapped[str | None] = mapped_column(String(32))
    selection_version: Mapped[int] = mapped_column(default=0, server_default=text("0"))
