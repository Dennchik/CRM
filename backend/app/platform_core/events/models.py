"""Core Outbox/Inbox: только транзакции глобальной базы платформы."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import CoreBase


class CoreOutboxEvent(CoreBase):
    __tablename__ = "core_outbox_events"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_core_event_key"),
        CheckConstraint(
            "schema_version > 0 AND attempts >= 0 AND replay_count >= 0", name="counters"
        ),
        CheckConstraint("status IN ('pending','retry','dispatched','dead')", name="status"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="payload"),
        Index("ix_core_outbox_due", "event_type", "status", "available_at", "created_at", "id"),
        Index("ix_core_outbox_tenant", "tenant_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    # Идентификатор сохраняется в истории без каскадного удаления Organization.
    tenant_id: Mapped[UUID | None] = mapped_column(Uuid)
    event_type: Mapped[str] = mapped_column(String(160))
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    producer: Mapped[str] = mapped_column(String(64))
    event_key: Mapped[str | None] = mapped_column(String(200))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    correlation_id: Mapped[UUID | None] = mapped_column(Uuid)
    causation_id: Mapped[UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    replay_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_type: Mapped[str | None] = mapped_column(String(200))


class CoreInboxMessage(CoreBase):
    __tablename__ = "core_inbox_messages"
    __table_args__ = (
        UniqueConstraint("consumer_code", "event_id", name="uq_core_inbox_consumer_event"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("core_outbox_events.id", ondelete="RESTRICT")
    )
    consumer_code: Mapped[str] = mapped_column(String(100))
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CoreEventAttempt(CoreBase):
    __tablename__ = "core_event_attempts"
    __table_args__ = (
        UniqueConstraint("event_id", "replay_count", "attempt_no", name="uq_core_event_attempt"),
        CheckConstraint("attempt_no > 0 AND replay_count >= 0", name="counters"),
        CheckConstraint("outcome IN ('dispatched','retry','dead')", name="outcome"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("core_outbox_events.id", ondelete="RESTRICT")
    )
    attempt_no: Mapped[int] = mapped_column(Integer)
    replay_count: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(20))
    error_type: Mapped[str | None] = mapped_column(String(200))
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
