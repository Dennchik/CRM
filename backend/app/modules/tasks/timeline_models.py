"""Сообщения и действия принадлежат задаче и хранятся в её базе организации."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantBase
from app.db.mixins import TenantEntityMixin


class TaskTimelineEntry(TenantEntityMixin, TenantBase):
    __tablename__ = "task_timeline_entries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "task_id"],
            ["tasks.tenant_id", "tasks.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "tenant_id",
            "task_id",
            "author_id",
            "client_message_id",
            name="uq_task_timeline_client_message",
        ),
        Index("ix_task_timeline_order", "tenant_id", "task_id", "position"),
        Index("ix_task_timeline_mentions", "mentions", postgresql_using="gin"),
        CheckConstraint(
            "(kind = 'message' AND body IS NOT NULL "
            "AND client_message_id IS NOT NULL AND event_code IS NULL) OR "
            "(kind = 'event' AND body IS NULL "
            "AND client_message_id IS NULL AND event_code IS NOT NULL)",
            name="entry_shape",
        ),
        CheckConstraint(
            "body IS NULL OR length(trim(body)) BETWEEN 1 AND 4000", name="body_length"
        ),
    )

    task_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
    position: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    author_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    author_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_message_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    event_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    event_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    mentions: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )


class TaskReadState(TenantBase):
    """Личный курсор чтения; идентификатор пользователя проверяется через ядро."""

    __tablename__ = "task_read_states"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "task_id"], ["tasks.tenant_id", "tasks.id"], ondelete="CASCADE"
        ),
        CheckConstraint("position >= 0", name="position_nonnegative"),
    )
    tenant_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    position: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
