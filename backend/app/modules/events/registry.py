from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.events.schemas import EventEnvelope

EventHandler = Callable[[AsyncSession, EventEnvelope], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class EventConsumer:
    consumer_code: str
    event_types: frozenset[str]
    handler: EventHandler
    minimum_schema_version: int = 1


_consumers: dict[str, EventConsumer] = {}


def register_consumer(consumer: EventConsumer) -> None:
    """Регистрирует доверенный consumer, поставляемый вместе с платформой."""
    if not consumer.consumer_code or len(consumer.consumer_code) > 100:
        raise ValueError("consumer_code должен содержать от 1 до 100 символов")
    if not consumer.event_types:
        raise ValueError("Consumer должен подписаться минимум на один event_type")
    if getattr(consumer, "minimum_schema_version", 1) < 1:
        raise ValueError("Минимальная версия сообщения должна быть положительной")
    existing = _consumers.get(consumer.consumer_code)
    if existing is not None and existing != consumer:
        raise ValueError(f"Consumer {consumer.consumer_code!r} уже зарегистрирован")
    _consumers[consumer.consumer_code] = consumer


def unregister_consumer(consumer_code: str) -> None:
    """Удаляет регистрацию; используется при тестировании и штатном отключении модуля."""
    _consumers.pop(consumer_code, None)


def consumers_for_event(
    event_type: str, schema_version: int | None = None
) -> tuple[EventConsumer, ...]:
    return tuple(
        consumer
        for _, consumer in sorted(_consumers.items())
        if event_type in consumer.event_types
        and (
            schema_version is None
            or schema_version >= getattr(consumer, "minimum_schema_version", 1)
        )
    )


def get_consumer(consumer_code: str) -> EventConsumer | None:
    return _consumers.get(consumer_code)
