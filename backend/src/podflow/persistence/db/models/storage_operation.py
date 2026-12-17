"""Durable intents for private upload and deletion recovery."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from podflow.persistence.db.base import Base, TimestampMixin


class StorageOperation(Base, TimestampMixin):
    __tablename__ = "storage_operations"
    __table_args__ = (
        CheckConstraint("kind IN ('upload', 'delete')", name="ck_storage_operations_kind"),
        CheckConstraint(
            "status IN ('pending', 'completed', 'aborted')", name="ck_storage_operations_status"
        ),
        CheckConstraint("attempt_count >= 0", name="ck_storage_operations_attempt_count"),
        CheckConstraint(
            "kind <> 'upload' OR (content_hash IS NOT NULL AND expected_size IS NOT NULL "
            "AND content_hash ~ '^[0-9a-f]{64}$' AND expected_size > 0)",
            name="ck_storage_operations_upload",
        ),
        CheckConstraint(
            "split_part(storage_path, '/', 1) = owner_id::text",
            name="ck_storage_operations_owner_path",
        ),
        Index(
            "uq_storage_operations_active_upload", "owner_id", "content_hash",
            unique=True, postgresql_where=text("kind = 'upload' AND status = 'pending'"),
        ),
        Index("ix_storage_operations_pending", "status", "next_attempt_at"),
        UniqueConstraint("kind", "storage_path", name="uq_storage_operations_kind_path"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth.users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    resource_id: Mapped[uuid.UUID | None]
    content_hash: Mapped[str | None] = mapped_column(String(64))
    expected_size: Mapped[int | None] = mapped_column(Integer)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_error_code: Mapped[str | None] = mapped_column(String(100))
