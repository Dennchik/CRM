"""Подключение поставляемых адаптеров событий без автоматического разрешения организациям."""

from app.modules.events.registry import EventConsumer, register_consumer
from app.modules.product_registry.interactions import CONSUMER_CODE, WAREHOUSE_PROFILE
from app.modules.tasks.contracts import TASK_COMPLETED, TASK_COMPLETED_SCHEMA
from app.modules.warehouse.events import DOCUMENT_SCHEMA, POSTED, REVERSED
from app.platform_core.automations.task_activity import handle_task_completion
from app.platform_core.automations.warehouse_activity import handle_warehouse_document


def register_product_event_consumers() -> None:
    register_consumer(
        EventConsumer(
            consumer_code=WAREHOUSE_PROFILE.consumer,
            event_types=frozenset({POSTED, REVERSED}),
            handler=handle_warehouse_document,
            minimum_schema_version=DOCUMENT_SCHEMA,
            supports_rule_instances=True,
        )
    )
    register_consumer(
        EventConsumer(
            consumer_code=CONSUMER_CODE,
            event_types=frozenset({TASK_COMPLETED}),
            handler=handle_task_completion,
            minimum_schema_version=TASK_COMPLETED_SCHEMA,
            supports_rule_instances=True,
        )
    )
