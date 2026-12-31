"""Публичное чтение доставки в проверенной организации, без выдачи содержимого сообщений."""

from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.events.models import EventDelivery, EventDeliveryAttempt, OutboxEvent


class DeliveryStatus(BaseModel):
    pending: int = 0
    processing: int = 0
    delivered: int = 0
    dead: int = 0
    deferred: int = 0
    retry_attempts: int = 0
    oldest_pending_seconds: int = 0


class DeliveryInfo(BaseModel):
    id: UUID
    event_id: UUID
    occurred_at: datetime
    status: str
    attempts: int
    replay_count: int
    last_error: str | None


class DeliveryPage(BaseModel):
    items: list[DeliveryInfo]
    total: int


async def consumer_status(
    session: AsyncSession, tenant_id: UUID, consumer_code: str
) -> DeliveryStatus:
    scope = (OutboxEvent.tenant_id == tenant_id, EventDelivery.consumer_code == consumer_code)
    rows = (
        await session.execute(
            select(EventDelivery.status, func.count())
            .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
            .where(*scope)
            .group_by(EventDelivery.status)
        )
    ).all()
    result = DeliveryStatus(**dict(rows))
    result.deferred = int(
        await session.scalar(
            select(func.count(EventDelivery.id))
            .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
            .where(
                *scope,
                EventDelivery.status == "pending",
                EventDelivery.last_error.like("Deferred:%"),
            )
        )
        or 0
    )
    oldest = await session.scalar(
        select(func.min(EventDelivery.created_at))
        .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
        .where(*scope, EventDelivery.status.in_(("pending", "processing")))
    )
    if oldest is not None:
        result.oldest_pending_seconds = max(0, int((datetime.now(UTC) - oldest).total_seconds()))
    result.retry_attempts = int(
        await session.scalar(
            select(func.count(EventDeliveryAttempt.id))
            .join(EventDelivery, EventDelivery.id == EventDeliveryAttempt.delivery_id)
            .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
            .where(
                *scope,
                EventDeliveryAttempt.outcome == "retry",
                or_(
                    EventDeliveryAttempt.error_type.is_(None),
                    EventDeliveryAttempt.error_type != "DeliveryDeferred",
                ),
            )
        )
        or 0
    )
    return result


async def consumer_deliveries(
    session: AsyncSession,
    tenant_id: UUID,
    consumer_code: str,
    *,
    limit: int,
    offset: int,
    status: str | None = None,
    sort_field: str = "occurred_at",
    sort_direction: str = "desc",
) -> DeliveryPage:
    conditions = [OutboxEvent.tenant_id == tenant_id, EventDelivery.consumer_code == consumer_code]
    if status:
        conditions.append(EventDelivery.status == status)
    statement = (
        select(EventDelivery, OutboxEvent.occurred_at)
        .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
        .where(*conditions)
    )
    total = int(await session.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    sort_column = {
        "occurred_at": OutboxEvent.occurred_at,
        "status": EventDelivery.status,
        "attempts": EventDelivery.attempts,
    }[sort_field]
    order = sort_column.asc() if sort_direction == "asc" else sort_column.desc()
    rows = (
        await session.execute(
            statement.order_by(order, EventDelivery.id).limit(limit).offset(offset)
        )
    ).all()
    return DeliveryPage(
        total=total,
        items=[
            DeliveryInfo(
                id=row.id,
                event_id=row.event_id,
                occurred_at=occurred_at,
                status=row.status,
                attempts=row.attempts,
                replay_count=row.replay_count,
                last_error=row.last_error,
            )
            for row, occurred_at in rows
        ],
    )


async def scoped_delivery(
    session: AsyncSession,
    tenant_id: UUID,
    consumer_code: str,
    delivery_id: UUID,
) -> EventDelivery | None:
    return await session.scalar(
        select(EventDelivery)
        .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
        .where(
            OutboxEvent.tenant_id == tenant_id,
            EventDelivery.consumer_code == consumer_code,
            EventDelivery.id == delivery_id,
        )
    )


async def delivery_attempts(
    session: AsyncSession,
    tenant_id: UUID,
    consumer_code: str,
    delivery_id: UUID,
) -> list[dict[str, object]]:
    rows = await session.scalars(
        select(EventDeliveryAttempt)
        .join(EventDelivery, EventDelivery.id == EventDeliveryAttempt.delivery_id)
        .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
        .where(
            OutboxEvent.tenant_id == tenant_id,
            EventDelivery.consumer_code == consumer_code,
            EventDelivery.id == delivery_id,
        )
        .order_by(EventDeliveryAttempt.replay_count, EventDeliveryAttempt.attempt_no)
    )
    return [
        {
            "attempt_no": row.attempt_no,
            "replay_count": row.replay_count,
            "outcome": row.outcome,
            "error_type": row.error_type,
            "started_at": row.started_at,
            "finished_at": row.finished_at,
        }
        for row in rows
    ]
