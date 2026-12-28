from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class OutboxEvent(Base):
    """Неизменяемый факт, записанный вместе с бизнес-изменением."""

    __tablename__ = "outbox_events"
    __table_args__ = (
        CheckConstraint("schema_version > 0", name="ck_outbox_events_schema_version"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_outbox_events_payload_object"),
        Index(
            "ix_outbox_events_pending",
            "created_at",
            "id",
            postgresql_where=text("dispatched_at IS NULL"),
        ),
        Index("ix_outbox_events_tenant_occurred", "tenant_id", "occurred_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(160), nullable=False)
    schema_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    producer: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    causation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EventDelivery(Base):
    """Состояние доставки одного события одному consumer."""

    __tablename__ = "event_deliveries"
    __table_args__ = (
        UniqueConstraint("consumer_code", "event_id", name="uq_event_deliveries_consumer_event"),
        CheckConstraint(
            "status IN ('pending', 'processing', 'delivered', 'dead')",
            name="ck_event_deliveries_status",
        ),
        CheckConstraint("attempts >= 0", name="ck_event_deliveries_attempts"),
        CheckConstraint("replay_count >= 0", name="ck_event_deliveries_replay_count"),
        Index("ix_event_deliveries_due", "status", "available_at", "created_at"),
        Index("ix_event_deliveries_lease", "status", "locked_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("outbox_events.id", ondelete="CASCADE"), nullable=False
    )
    consumer_code: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    replay_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class EventDeliveryAttempt(Base):
    """Неизменяемая запись результата каждой попытки доставки."""

    __tablename__ = "event_delivery_attempts"
    __table_args__ = (
        UniqueConstraint(
            "delivery_id",
            "replay_count",
            "attempt_no",
            name="uq_event_delivery_attempts_delivery_cycle_attempt",
        ),
        CheckConstraint(
            "outcome IN ('delivered', 'duplicate', 'retry', 'dead', 'lease_expired')",
            name="ck_event_delivery_attempts_outcome",
        ),
        CheckConstraint("attempt_no > 0", name="ck_event_delivery_attempts_attempt_no"),
        Index("ix_event_delivery_attempts_finished_at", "finished_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    delivery_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("event_deliveries.id", ondelete="CASCADE"), nullable=False
    )
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    replay_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error_type: Mapped[str | None] = mapped_column(String(200), nullable=True)


class InboxMessage(Base):
    """Дедупликационный маркер consumer, фиксируемый с его побочным эффектом."""

    __tablename__ = "inbox_messages"
    __table_args__ = (
        UniqueConstraint("consumer_code", "event_id", name="uq_inbox_messages_consumer_event"),
        Index("ix_inbox_messages_processed_at", "processed_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("outbox_events.id", ondelete="CASCADE"), nullable=False
    )
    consumer_code: Mapped[str] = mapped_column(String(100), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
