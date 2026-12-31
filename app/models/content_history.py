"""Copy and asset references before an in-place edit or a full rerun."""

from sqlalchemy import JSON, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import AuditMixin, Base


class ContentHistory(Base, AuditMixin):
    __tablename__ = "ac_content_history"
    __table_args__ = (Index("ix_content_history_sku", "tenant_id", "sku_id", "create_time"),)
    sku_id: Mapped[str] = mapped_column(String(32))
    task_id: Mapped[str] = mapped_column(String(32))
    execution_id: Mapped[str] = mapped_column(String(32))
    generation_round: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(16))
    content: Mapped[dict] = mapped_column(JSON)
    asset_ids: Mapped[list] = mapped_column(JSON)
    review: Mapped[dict | None] = mapped_column(JSON)
