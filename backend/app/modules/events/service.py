import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.events.errors import DeliveryDeferred
from app.modules.events.models import (
    EventDelivery,
    EventDeliveryAttempt,
    InboxMessage,
    OutboxEvent,
)
from app.modules.events.registry import consumers_for_event, get_consumer
from app.modules.events.schemas import EventEnvelope

_EVENT_TYPE = re.compile(r"[a-z][a-z0-9]*(?:\.[a-z][a-z0-9_]*)*\Z")
_PRODUCER = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*\Z")


async def publish_event(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    event_type: str,
    producer: str,
    payload: dict[str, Any],
    schema_version: int = 1,
    correlation_id: UUID | None = None,
    causation_id: UUID | None = None,
    occurred_at: datetime | None = None,
) -> UUID:
    """Добавляет событие в текущую транзакцию; самостоятельного commit нет."""
    if not _EVENT_TYPE.fullmatch(event_type) or len(event_type) > 160:
        raise ValueError("Некорректный event_type")
    if not _PRODUCER.fullmatch(producer) or len(producer) > 64:
        raise ValueError("Некорректный producer")
    if schema_version < 1:
        raise ValueError("schema_version должен быть положительным")
    if not isinstance(payload, dict):
        raise ValueError("payload должен быть JSON-объектом")
    json.dumps(payload, allow_nan=False)

    event_id = uuid4()
    session.add(
        OutboxEvent(
            id=event_id,
            tenant_id=tenant_id,
            event_type=event_type,
            schema_version=schema_version,
            producer=producer,
            occurred_at=occurred_at or datetime.now(UTC),
            correlation_id=correlation_id,
            causation_id=causation_id,
            payload=payload,
        )
    )
    return event_id


async def dispatch_pending_events(session: AsyncSession, *, batch_size: int) -> tuple[int, int]:
    """Создаёт адресные доставки для подписчиков и помечает Outbox как распределённый."""
    now = datetime.now(UTC)
    events = list(
        await session.scalars(
            select(OutboxEvent)
            .where(OutboxEvent.dispatched_at.is_(None))
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    delivery_count = 0
    for event in events:
        for consumer in consumers_for_event(
            event.event_type,
            event.schema_version,
            UUID(str(event.payload["rule_id"]))
            if event.schema_version == 3 and event.payload.get("rule_id")
            else None,
        ):
            session.add(
                EventDelivery(
                    event_id=event.id,
                    consumer_code=consumer.consumer_code,
                    status="pending",
                    available_at=now,
                )
            )
            delivery_count += 1
        event.dispatched_at = now
    await session.flush()
    return len(events), delivery_count


async def claim_pending_deliveries(
    session: AsyncSession,
    *,
    worker_id: str,
    batch_size: int,
    lease_seconds: int,
    max_attempts: int,
    now: datetime | None = None,
) -> list[UUID]:
    """Атомарно резервирует due deliveries; просроченные leases доступны повторно."""
    current = now or datetime.now(UTC)
    expired_before = current - timedelta(seconds=lease_seconds)
    rows = list(
        await session.scalars(
            select(EventDelivery)
            .where(
                or_(
                    and_(EventDelivery.status == "pending", EventDelivery.available_at <= current),
                    and_(
                        EventDelivery.status == "processing",
                        EventDelivery.locked_at.is_not(None),
                        EventDelivery.locked_at < expired_before,
                    ),
                )
            )
            .order_by(EventDelivery.available_at, EventDelivery.created_at, EventDelivery.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    claimed: list[UUID] = []
    for row in rows:
        if row.status == "processing" and row.locked_at is not None:
            session.add(
                EventDeliveryAttempt(
                    delivery_id=row.id,
                    attempt_no=row.attempts,
                    replay_count=row.replay_count,
                    outcome="lease_expired",
                    started_at=row.locked_at,
                    finished_at=current,
                    error_type="WorkerLeaseExpired",
                )
            )
            if await _failure_count(session, row) >= max_attempts:
                row.status = "dead"
                row.last_error = "WorkerLeaseExpired"
                row.locked_at = None
                row.locked_by = None
                continue
        row.status = "processing"
        row.attempts += 1
        row.locked_at = current
        row.locked_by = worker_id
        claimed.append(row.id)
    await session.flush()
    return claimed


def _event_envelope(event: OutboxEvent) -> EventEnvelope:
    return EventEnvelope(
        event_id=event.id,
        event_type=event.event_type,
        schema_version=event.schema_version,
        tenant_id=event.tenant_id,
        occurred_at=event.occurred_at,
        producer=event.producer,
        correlation_id=event.correlation_id,
        causation_id=event.causation_id,
        payload=event.payload,
    )


async def _failure_count(session: AsyncSession, delivery: EventDelivery) -> int:
    """Паузы продукта не считаются ошибками и не исчерпывают число повторов."""
    value = await session.scalar(
        select(func.count(EventDeliveryAttempt.id)).where(
            EventDeliveryAttempt.delivery_id == delivery.id,
            EventDeliveryAttempt.replay_count == delivery.replay_count,
            EventDeliveryAttempt.outcome.in_(("retry", "dead", "lease_expired")),
            or_(
                EventDeliveryAttempt.error_type.is_(None),
                EventDeliveryAttempt.error_type != "DeliveryDeferred",
            ),
        )
    )
    return int(value or 0)


async def _record_delivery_failure(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    delivery_id: UUID,
    worker_id: str,
    max_attempts: int,
    retry_base_seconds: int,
    retry_max_seconds: int,
    error_type: str,
) -> str:
    async with session_factory() as session:
        async with session.begin():
            delivery = await session.scalar(
                select(EventDelivery).where(EventDelivery.id == delivery_id).with_for_update()
            )
            if (
                delivery is None
                or delivery.status != "processing"
                or delivery.locked_by != worker_id
            ):
                return "lease_lost"
            finished_at = datetime.now(UTC)
            failures = await _failure_count(session, delivery) + 1
            is_dead = failures >= max_attempts
            outcome = "dead" if is_dead else "retry"
            session.add(
                EventDeliveryAttempt(
                    delivery_id=delivery.id,
                    attempt_no=delivery.attempts,
                    replay_count=delivery.replay_count,
                    outcome=outcome,
                    started_at=delivery.locked_at or finished_at,
                    finished_at=finished_at,
                    error_type=error_type[:200],
                )
            )
            delivery.status = "dead" if is_dead else "pending"
            delivery.available_at = finished_at + timedelta(
                seconds=min(
                    retry_base_seconds * (2 ** min(30, max(0, failures - 1))),
                    retry_max_seconds,
                )
            )
            delivery.last_error = error_type[:200]
            delivery.locked_at = None
            delivery.locked_by = None
            return "dead" if is_dead else "retry"


async def _record_deferred_delivery(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    delivery_id: UUID,
    worker_id: str,
    reason: str,
    retry_seconds: int,
) -> str:
    async with session_factory() as session, session.begin():
        delivery = await session.scalar(
            select(EventDelivery).where(EventDelivery.id == delivery_id).with_for_update()
        )
        if delivery is None or delivery.status != "processing" or delivery.locked_by != worker_id:
            return "lease_lost"
        now = datetime.now(UTC)
        session.add(
            EventDeliveryAttempt(
                delivery_id=delivery.id,
                attempt_no=delivery.attempts,
                replay_count=delivery.replay_count,
                outcome="retry",
                error_type="DeliveryDeferred",
                started_at=delivery.locked_at or now,
                finished_at=now,
            )
        )
        delivery.status = "pending"
        delivery.available_at = now + timedelta(seconds=max(1, retry_seconds))
        delivery.last_error = "Deferred:" + reason[:180]
        delivery.locked_at = None
        delivery.locked_by = None
    return "deferred"


async def process_delivery(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    delivery_id: UUID,
    worker_id: str,
    max_attempts: int,
    retry_base_seconds: int,
    retry_max_seconds: int,
    expected_tenant_id: UUID | None = None,
) -> str:
    """Выполняет consumer и фиксирует Inbox + его изменения + ACK одной транзакцией."""
    try:
        async with session_factory() as session:
            async with session.begin():
                delivery = await session.scalar(
                    select(EventDelivery).where(EventDelivery.id == delivery_id).with_for_update()
                )
                if (
                    delivery is None
                    or delivery.status != "processing"
                    or delivery.locked_by != worker_id
                ):
                    return "lease_lost"
                event = await session.get(OutboxEvent, delivery.event_id)
                consumer = get_consumer(delivery.consumer_code)
                if (
                    event is None
                    or consumer is None
                    or event.event_type not in consumer.event_types
                ):
                    raise RuntimeError("Consumer или исходное событие больше не зарегистрированы")
                if expected_tenant_id is not None and event.tenant_id != expected_tenant_id:
                    raise ValueError("Событие не принадлежит выбранной организации")
                if event.schema_version < getattr(consumer, "minimum_schema_version", 1):
                    raise ValueError("Получатель не принимает эту версию сообщения")

                inserted_id = await session.scalar(
                    pg_insert(InboxMessage)
                    .values(event_id=event.id, consumer_code=consumer.consumer_code)
                    .on_conflict_do_nothing(index_elements=["consumer_code", "event_id"])
                    .returning(InboxMessage.id)
                )
                if inserted_id is not None:
                    await consumer.handler(session, _event_envelope(event))
                    outcome = "delivered"
                else:
                    outcome = "duplicate"

                finished_at = datetime.now(UTC)
                session.add(
                    EventDeliveryAttempt(
                        delivery_id=delivery.id,
                        attempt_no=delivery.attempts,
                        replay_count=delivery.replay_count,
                        outcome=outcome,
                        started_at=delivery.locked_at or finished_at,
                        finished_at=finished_at,
                    )
                )
                delivery.status = "delivered"
                delivery.delivered_at = finished_at
                delivery.locked_at = None
                delivery.locked_by = None
                delivery.last_error = None
        return "delivered"
    except DeliveryDeferred as exc:
        return await _record_deferred_delivery(
            session_factory,
            delivery_id=delivery_id,
            worker_id=worker_id,
            reason=exc.reason,
            retry_seconds=min(30, retry_max_seconds),
        )
    except Exception as exc:
        return await _record_delivery_failure(
            session_factory,
            delivery_id=delivery_id,
            worker_id=worker_id,
            max_attempts=max_attempts,
            retry_base_seconds=retry_base_seconds,
            retry_max_seconds=retry_max_seconds,
            error_type=type(exc).__name__,
        )


async def replay_dead_delivery(
    session: AsyncSession, *, event_id: UUID, consumer_code: str
) -> bool:
    """Возвращает dead delivery в очередь; успешный Inbox повторно не исполняется."""
    consumer = get_consumer(consumer_code)
    if consumer is None:
        raise ValueError("Consumer не зарегистрирован в текущем процессе")
    event = await session.get(OutboxEvent, event_id)
    if (
        event is None
        or event.event_type not in consumer.event_types
        or event.schema_version < getattr(consumer, "minimum_schema_version", 1)
    ):
        raise ValueError("Consumer не подписан на указанный event")
    inbox_id = await session.scalar(
        select(InboxMessage.id).where(
            InboxMessage.consumer_code == consumer_code, InboxMessage.event_id == event_id
        )
    )
    if inbox_id is not None:
        return False
    delivery = await session.scalar(
        select(EventDelivery)
        .where(EventDelivery.consumer_code == consumer_code, EventDelivery.event_id == event_id)
        .with_for_update()
    )
    if delivery is None:
        session.add(EventDelivery(event_id=event_id, consumer_code=consumer_code, status="pending"))
        return True
    if delivery.status != "dead":
        return False
    delivery.status = "pending"
    delivery.replay_count += 1
    delivery.attempts = 0
    delivery.available_at = datetime.now(UTC)
    delivery.last_error = None
    delivery.locked_at = None
    delivery.locked_by = None
    delivery.delivered_at = None
    return True


async def delivery_counts(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(
        select(EventDelivery.status, func.count()).group_by(EventDelivery.status)
    )
    return {status: count for status, count in rows}
