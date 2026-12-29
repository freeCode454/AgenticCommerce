from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from .base import AuditMixin, Base


class User(Base, AuditMixin):
    __tablename__ = "ac_user"
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    password: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="operator")
    status: Mapped[str] = mapped_column(String(32), default="active")
    invite_digest: Mapped[str | None] = mapped_column(String(64))
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    __table_args__ = (
        Index("uq_current_user_email", func.lower(func.btrim(email)), unique=True,
              postgresql_where=text("is_deleted = 0")),
    )
