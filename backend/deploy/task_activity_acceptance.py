"""Приёмка первого взаимодействия продуктов только в выделенной локальной организации.

Создаёт приёмочные задачи и активности; данные не удаляет, миграции не применяет.
Сбой после записи результата вводится только в текущем процессе проверки.
"""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import dispose_core_database
from app.core.security import create_access_token
from app.main import app
from app.modules.activities.models import Activity
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.models import EventDelivery, InboxMessage, OutboxEvent
from app.modules.events.registry import get_consumer
from app.modules.events.service import process_delivery
from app.modules.product_registry.interactions import CONSUMER_CODE
from app.modules.tasks.events import publish_task_completion
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from deploy.warehouse_p14_preflight import preflight

TENANT = UUID("f43d31eb-9ff4-4afa-84bc-d797bdfba551")
OWNER = UUID("03b3d01e-15db-4d15-b9d9-6d8ceb71326c")
COMPANY = "67835143-9cf8-496b-906f-849aef840d63"
BASE = "/api/v1/organizations/current/automations/task-completion-activity"


async def main() -> None:
    readiness = await preflight(TENANT)
    if not readiness.get("ready"):
        raise RuntimeError("Приёмочная организация не готова")
    resolver = create_tenant_database_resolver(get_settings())
    app.state.tenant_database_resolver = resolver
    factory = await resolver.get_background_session_factory(TENANT)
    report: dict[str, object] = {"tenant_id": str(TENANT), "migrations": False}
    title = "P3 приёмка " + uuid4().hex[:10]
    worker = "p3-acceptance-" + uuid4().hex[:10]
    consumer = get_consumer(CONSUMER_CODE)
    assert consumer is not None
    headers = {"Authorization": "Bearer " + create_access_token(OWNER), "X-Tenant-ID": str(TENANT)}

    async def stage_completion(session, context, task):
        # Резервируем приёмочную доставку в транзакции задачи, чтобы штатный
        # исполнитель не опередил введение проверочного сбоя.
        selected_event = await publish_task_completion(session, context, task)
        await session.flush()
        event = await session.get(OutboxEvent, selected_event)
        assert event is not None
        event.dispatched_at = datetime.now(UTC)
        session.add(
            EventDelivery(
                event_id=selected_event,
                consumer_code=CONSUMER_CODE,
                status="pending",
                available_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
        return selected_event

    async def counts() -> tuple[int, int]:
        async with factory() as session:
            activities = await session.scalar(
                select(func.count())
                .select_from(Activity)
                .where(Activity.tenant_id == TENANT, Activity.description.contains(title))
            )
            inbox = await session.scalar(
                select(func.count())
                .select_from(InboxMessage)
                .where(
                    InboxMessage.event_id == event_id, InboxMessage.consumer_code == CONSUMER_CODE
                )
            )
            return int(activities or 0), int(inbox or 0)

    async def lease(delivery_id: UUID) -> None:
        async with factory() as session, session.begin():
            delivery = await session.get(EventDelivery, delivery_id, with_for_update=True)
            assert delivery is not None
            delivery.status = "processing"
            delivery.locked_at = datetime.now(UTC)
            delivery.locked_by = worker
            delivery.attempts += 1

    async def process(delivery_id: UUID) -> str:
        return await process_delivery(
            factory,
            delivery_id=delivery_id,
            worker_id=worker,
            max_attempts=3,
            retry_base_seconds=1,
            retry_max_seconds=30,
            expected_tenant_id=TENANT,
        )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://acceptance", headers=headers
    ) as client:

        async def request(method: str, path: str, **kwargs):
            response = await client.request(method, path, **kwargs)
            if response.status_code >= 400:
                # Тело запроса, реквизиты подключения и заголовки не печатаются.
                raise RuntimeError(
                    f"{method} {path}: {response.status_code}: {response.text[:600]}"
                )
            return response.json()

        initial = await request("GET", BASE)
        await request("PUT", BASE, json={"enabled": True, "expected_version": initial["version"]})
        try:
            task = await request(
                "POST", "/api/v1/tasks", json={"title": title, "company_id": COMPANY}
            )
            task_id = task["id"]
            with patch("app.modules.tasks.service.publish_task_completion", stage_completion):
                await request("PATCH", f"/api/v1/tasks/{task_id}", json={"status": "done"})
            async with factory() as session, session.begin():
                event = await session.scalar(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == TENANT,
                        OutboxEvent.event_type == "tasks.task.completed",
                        OutboxEvent.payload["task_id"].astext == task_id,
                    )
                    .order_by(OutboxEvent.created_at.desc())
                )
                assert event is not None and event.schema_version == 2
                event_id = event.id
                event.dispatched_at = datetime.now(UTC)
                delivery = await session.scalar(
                    select(EventDelivery)
                    .where(
                        EventDelivery.event_id == event_id,
                        EventDelivery.consumer_code == CONSUMER_CODE,
                    )
                    .with_for_update()
                )
                if delivery is None:
                    delivery = EventDelivery(
                        event_id=event_id, consumer_code=CONSUMER_CODE, status="pending"
                    )
                    session.add(delivery)
                    await session.flush()
                delivery_id = delivery.id
            await lease(delivery_id)

            async def paused_product(session, envelope):
                raise DeliveryDeferred("product_unavailable")

            with patch(
                "app.modules.events.service.get_consumer",
                return_value=replace(consumer, handler=paused_product),
            ):
                assert await process(delivery_id) == "deferred"
            assert await counts() == (0, 0)
            report["deferred_without_business_effect"] = True
            await lease(delivery_id)

            async def fail_after_result(session, envelope):
                await consumer.handler(session, envelope)
                raise RuntimeError("Контролируемый сбой до фиксации")

            with patch(
                "app.modules.events.service.get_consumer",
                return_value=replace(consumer, handler=fail_after_result),
            ):
                assert await process(delivery_id) == "retry"
            assert await counts() == (0, 0), "Результат и отметка должны откатиться вместе"
            report["rollback_activity_and_inbox"] = True
            await lease(delivery_id)
            with patch(
                "app.modules.events.service.get_consumer",
                return_value=replace(consumer, handler=fail_after_result),
            ):
                assert (
                    await process_delivery(
                        factory,
                        delivery_id=delivery_id,
                        worker_id=worker,
                        max_attempts=2,
                        retry_base_seconds=1,
                        retry_max_seconds=30,
                        expected_tenant_id=TENANT,
                    )
                    == "dead"
                )
            replay = await request(
                "POST",
                f"{BASE}/deliveries/{delivery_id}/replay",
                json={"reason": "Приёмочный повтор после контролируемого сбоя"},
            )
            assert replay["replayed"] is True
            report["dead_and_authorized_replay"] = True
            await lease(delivery_id)
            assert await process(delivery_id) == "delivered"
            assert await counts() == (1, 1)
            report["retry_one_activity"] = True
            await lease(delivery_id)
            outcomes = await asyncio.gather(process(delivery_id), process(delivery_id))
            assert sorted(outcomes) == ["delivered", "lease_lost"]
            assert await counts() == (1, 1)
            report["duplicate_no_second_activity"] = True
            report["concurrent_delivery_once"] = True
            history = await request(
                "GET",
                "/api/v1/activities",
                params={"company_id": COMPANY, "sort_by": "author_name", "order": "asc"},
            )
            item = next(row for row in history["items"] if title in row["description"])
            assert item["author_id"] == str(OWNER)
            report["company_history_and_actual_actor"] = True
            await request("PATCH", f"/api/v1/tasks/{task_id}", json={"status": "open"})
            with patch("app.modules.tasks.service.publish_task_completion", stage_completion):
                await request("PATCH", f"/api/v1/tasks/{task_id}", json={"status": "done"})
            async with factory() as session, session.begin():
                second = await session.scalar(
                    select(OutboxEvent).where(
                        OutboxEvent.tenant_id == TENANT,
                        OutboxEvent.event_type == "tasks.task.completed",
                        OutboxEvent.payload["task_id"].astext == task_id,
                        OutboxEvent.id != event_id,
                    )
                )
                assert second is not None
                second.dispatched_at = datetime.now(UTC)
                delivery2 = await session.scalar(
                    select(EventDelivery).where(
                        EventDelivery.event_id == second.id,
                        EventDelivery.consumer_code == CONSUMER_CODE,
                    )
                )
                assert delivery2 is not None
                second_id = delivery2.id
            await lease(second_id)
            assert await process(second_id) == "delivered"
            assert (await counts())[0] == 2
            report["recompletion_new_activity"] = True
            report["monitoring"] = await request("GET", BASE + "/status")
            report["attempt_history"] = await request(
                "GET", f"{BASE}/deliveries/{delivery_id}/attempts"
            )
            report["task_id"] = task_id
            report["event_id"] = str(event_id)
        finally:
            current = await request("GET", BASE)
            if current["enabled"] != initial["enabled"]:
                await request(
                    "PUT",
                    BASE,
                    json={"enabled": initial["enabled"], "expected_version": current["version"]},
                )
            report["initial_enabled_restored"] = True
    await resolver.dispose()
    await dispose_core_database()
    target = (
        Path(__file__).resolve().parents[2]
        / "Instructions/_archive/2026-12-31/P3 — Приёмка взаимодействия.json"
    )
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {key: value for key, value in report.items() if isinstance(value, bool)},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
