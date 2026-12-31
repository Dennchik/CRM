"""Подключение поставляемых адаптеров событий без автоматического разрешения организациям."""

from app.modules.events.registry import EventConsumer, register_consumer
from app.modules.product_registry.interactions import CONSUMER_CODE
from app.modules.tasks.contracts import TASK_COMPLETED, TASK_COMPLETED_SCHEMA
from app.platform_core.automations.task_activity import handle_task_completion


def register_product_event_consumers() -> None:
    register_consumer(
        EventConsumer(
            consumer_code=CONSUMER_CODE,
            event_types=frozenset({TASK_COMPLETED}),
            handler=handle_task_completion,
            minimum_schema_version=TASK_COMPLETED_SCHEMA,
        )
    )
