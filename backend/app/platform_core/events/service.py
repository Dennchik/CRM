"""Короткие атомарные Core-only обработчики. Tenant-эффекты выполняет очередь TDM.

Обработчики не выполняют сетевые вызовы и не фиксируют транзакцию самостоятельно.
Outbox, Inbox и поручения TDM сохраняются одной Core-транзакцией. Поэтому lease
для этой короткой стадии не нужен: SKIP LOCKED и rollback освобождают запись
при падении процесса. Долгие операции уже используют leases отдельного TDM Worker.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.platform_core.events.models import CoreEventAttempt, CoreInboxMessage, CoreOutboxEvent
from app.platform_core.events.schemas import CORE_PAYLOADS, CorePayload


class CoreEventConflict(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class CoreSubscription:
    consumer_code: str
    event_type: str
    handler: Callable[[AsyncSession, CoreOutboxEvent], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class CoreCycleResult:
    dispatched: int = 0
    retried: int = 0
    dead: int = 0


def validate_payload(event: CoreOutboxEvent) -> CorePayload:
    model = CORE_PAYLOADS.get(event.event_type)
    if model is None or event.schema_version != 1:
        raise CoreEventConflict("Неизвестный контракт Core-события.")
    payload = model.model_validate(event.payload)
    if payload.tenant_id != event.tenant_id:
        raise CoreEventConflict("Организация в событии не совпадает с payload.")
    return payload


async def publish_core_event(
    session: AsyncSession,
    payload: CorePayload,
    *,
    event_key: str | None = None,
    producer: str = "platform.core",
    correlation_id: UUID | None = None,
    causation_id: UUID | None = None,
) -> UUID:
    """Только добавляет событие в переданную Core-транзакцию, без commit."""
    if CORE_PAYLOADS.get(payload.event_type) is not type(payload):
        raise CoreEventConflict("Payload не принадлежит зарегистрированному Core-контракту.")
    if event_key is not None and (not event_key or len(event_key) > 200):
        raise CoreEventConflict("Ключ Core-события должен содержать 1–200 символов.")
    if not producer or len(producer) > 64:
        raise CoreEventConflict("Некорректный источник Core-события.")
    identifier = uuid4()
    body = payload.model_dump(mode="json")
    statement = insert(CoreOutboxEvent).values(
        id=identifier,
        tenant_id=payload.tenant_id,
        event_type=payload.event_type,
        schema_version=1,
        producer=producer,
        payload=body,
        event_key=event_key,
        occurred_at=datetime.now(UTC),
        correlation_id=correlation_id or identifier,
        causation_id=causation_id,
    )
    if event_key is not None:
        statement = statement.on_conflict_do_nothing(index_elements=[CoreOutboxEvent.event_key])
    created = await session.scalar(statement.returning(CoreOutboxEvent.id))
    if created is not None:
        return created
    existing = await session.scalar(
        select(CoreOutboxEvent).where(CoreOutboxEvent.event_key == event_key)
    )
    if (
        existing is None
        or existing.event_type != payload.event_type
        or existing.tenant_id != payload.tenant_id
        or existing.payload != body
        or existing.producer != producer
    ):
        raise CoreEventConflict("Ключ Core-события занят другим фактом.")
    return existing.id


async def run_core_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    subscriptions: tuple[CoreSubscription, ...] | None = None,
) -> CoreCycleResult:
    from app.platform_core.events.handlers import core_subscriptions

    active = core_subscriptions() if subscriptions is None else subscriptions
    if len({item.consumer_code for item in active}) != len(active):
        raise CoreEventConflict("Core consumer_code должен быть уникальным.")
    dispatched = retried = dead = 0
    if not active:
        return CoreCycleResult()
    now = datetime.now(UTC)
    async with session_factory() as session, session.begin():
        events = list(
            await session.scalars(
                select(CoreOutboxEvent)
                .where(
                    CoreOutboxEvent.status.in_({"pending", "retry"}),
                    CoreOutboxEvent.available_at <= now,
                    CoreOutboxEvent.event_type.in_({item.event_type for item in active}),
                )
                .order_by(CoreOutboxEvent.created_at, CoreOutboxEvent.id)
                .limit(settings.event_worker_batch_size)
                .with_for_update(skip_locked=True)
            )
        )
        for event in events:
            attempt = event.attempts + 1
            error_type = None
            try:
                async with session.begin_nested():
                    validate_payload(event)
                    for subscription in active:
                        if subscription.event_type != event.event_type:
                            continue
                        marker = await session.scalar(
                            select(CoreInboxMessage.id).where(
                                CoreInboxMessage.event_id == event.id,
                                CoreInboxMessage.consumer_code == subscription.consumer_code,
                            )
                        )
                        if marker is not None:
                            continue
                        await subscription.handler(session, event)
                        session.add(
                            CoreInboxMessage(
                                event_id=event.id, consumer_code=subscription.consumer_code
                            )
                        )
                    await session.flush()
            except Exception as exc:
                # Текст исключения может содержать URL/параметры запроса. Храним только тип.
                error_type = type(exc).__name__
                terminal = (
                    isinstance(exc, (CoreEventConflict, ValidationError))
                    or attempt >= settings.event_worker_max_attempts
                )
                outcome = "dead" if terminal else "retry"
                event.status = outcome
                event.available_at = now + timedelta(
                    seconds=min(
                        settings.event_worker_retry_base_seconds * 2 ** (attempt - 1),
                        settings.event_worker_retry_max_seconds,
                    )
                )
                event.last_error_type = error_type
                dead += terminal
                retried += not terminal
            else:
                outcome = "dispatched"
                event.status = "dispatched"
                event.dispatched_at = datetime.now(UTC)
                event.last_error_type = None
                dispatched += 1
            event.attempts = attempt
            session.add(
                CoreEventAttempt(
                    event_id=event.id,
                    replay_count=event.replay_count,
                    attempt_no=attempt,
                    outcome=outcome,
                    error_type=error_type,
                )
            )
    return CoreCycleResult(dispatched, retried, dead)


async def retry_core_event(session: AsyncSession, event_id: UUID) -> None:
    event = await session.scalar(
        select(CoreOutboxEvent).where(CoreOutboxEvent.id == event_id).with_for_update()
    )
    if event is None or event.status not in {"retry", "dead"}:
        raise CoreEventConflict("Повтор возможен только для Core-события с ошибкой.")
    event.status = "pending"
    event.attempts = 0
    event.replay_count += 1
    event.available_at = datetime.now(UTC)
    event.last_error_type = None
