"""Приёмка нескольких правил только в прежней выделенной организации.

Без --execute — только чтение готовности. Создаёт четыре выключенных правила
двух сценариев, одну задачу и две активности. После проверки все новые правила
выключены. Исходные правила, складские документы и остатки не меняются.
"""

import argparse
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
from app.modules.events.models import EventDelivery, OutboxEvent
from app.modules.events.registry import get_consumer
from app.modules.events.service import process_delivery, publish_event
from app.modules.product_registry import interactions
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from deploy.task_activity_acceptance import COMPANY, OWNER, TENANT
from deploy.warehouse_p14_preflight import preflight


async def main(execute: bool) -> None:
    ready = await preflight(TENANT)
    if not ready.get("ready"):
        raise RuntimeError("Приёмочная организация не готова")
    if not execute:
        print(json.dumps({"ready": True, "writes": False}))
        await dispose_core_database()
        return
    resolver = create_tenant_database_resolver(get_settings())
    app.state.tenant_database_resolver = resolver
    factory = await resolver.get_background_session_factory(TENANT)
    headers = {"Authorization": "Bearer " + create_access_token(OWNER), "X-Tenant-ID": str(TENANT)}
    prefix = "P5.3 правила " + uuid4().hex[:8]
    created = []
    deliveries = []
    checks = {}
    report = {"tenant_id": str(TENANT), "checks": checks, "rule_ids": [], "migrations": False}
    worker = "rules-acceptance-" + uuid4().hex[:8]
    base = "/api/v1/organizations/current/automations/"

    async def stage(session, **kwargs):
        identifier = await publish_event(session, **kwargs)
        if kwargs.get("schema_version") == 3:
            rule_id = UUID(kwargs["payload"]["rule_id"])
            if any(row[1] == rule_id for row in created):
                event = await session.get(OutboxEvent, identifier)
                assert event is not None
                event.dispatched_at = datetime.now(UTC)
                profile = interactions.rule_profile(interactions.TASK_PROFILE, rule_id)
                delivery = EventDelivery(
                    event_id=identifier,
                    consumer_code=profile.consumer,
                    status="pending",
                    available_at=datetime.now(UTC) + timedelta(days=1),
                )
                session.add(delivery)
                await session.flush()
                deliveries.append((delivery.id, profile.consumer))
        return identifier

    async def process(row):
        async with factory() as session, session.begin():
            delivery = await session.get(EventDelivery, row[0], with_for_update=True)
            assert delivery is not None
            delivery.status = "processing"
            delivery.locked_by = worker
            delivery.locked_at = datetime.now(UTC)
            delivery.attempts += 1
        return await process_delivery(
            factory,
            delivery_id=row[0],
            worker_id=worker,
            max_attempts=5,
            retry_base_seconds=1,
            retry_max_seconds=30,
            expected_tenant_id=TENANT,
        )

    async def count():
        async with factory() as session:
            return await session.scalar(
                select(func.count())
                .select_from(Activity)
                .where(Activity.tenant_id == TENANT, Activity.description.contains(prefix))
            )

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://acceptance", headers=headers
        ) as client:

            async def request(method, path, **kwargs):
                response = await client.request(method, path, **kwargs)
                if response.status_code >= 400:
                    raise RuntimeError(f"Ошибка приёмки: {response.status_code}")
                return response.json()

            for profile, suffix in [
                (interactions.TASK_PROFILE, "task-completion-activity"),
                (interactions.WAREHOUSE_PROFILE, "warehouse-document-activity"),
            ]:
                root = base + suffix
                original = await request("GET", root)
                if original["enabled"]:
                    raise RuntimeError(
                        "Исходное правило приёмочной организации должно быть выключено"
                    )
                catalog = await request("GET", root + "/rules")
                if any(row["enabled"] for row in catalog["items"]):
                    raise RuntimeError("Уже есть включённое приёмочное правило")
                for index in range(2):
                    result = await request(
                        "POST",
                        root + "/rules",
                        json={"name": f"{prefix} {profile.product} {index + 1}"},
                    )
                    identifier = UUID(result["id"])
                    path = root + "/rules/" + str(identifier)
                    created.append((path, identifier))
                    value = await request("GET", path)
                    checks[f"created_disabled_{profile.product}_{index}"] = not value["enabled"]
                    definition = profile.definition().model_dump(mode="json")
                    definition["name"] = result["name"]
                    definition["title_contains"] = prefix
                    value = await request(
                        "PUT",
                        path + "/draft",
                        json={
                            "expected_draft_version": value["designer"]["draft_version"],
                            "definition": definition,
                        },
                    )
                    value = await request(
                        "POST",
                        path + "/publish",
                        json={
                            "expected_draft_version": value["designer"]["draft_version"],
                            "expected_configuration_version": value["version"],
                        },
                    )
                    checks[f"published_independently_{profile.product}_{index}"] = not value[
                        "enabled"
                    ]
                    if profile.product == "tasks":
                        await request(
                            "PUT",
                            path,
                            json={"enabled": True, "expected_version": value["version"]},
                        )
            task = await request(
                "POST", "/api/v1/tasks", json={"title": prefix, "company_id": COMPANY}
            )
            report["task_id"] = task["id"]
            with patch("app.modules.tasks.events.publish_event", stage):
                await request("PATCH", f"/api/v1/tasks/{task['id']}", json={"status": "done"})
            checks["two_separate_deliveries"] = (
                len(deliveries) == 2 and deliveries[0][1] != deliveries[1][1]
            )
            consumer = get_consumer(deliveries[0][1])
            assert consumer is not None

            async def fail(session, event):
                await consumer.handler(session, event)
                raise RuntimeError("Контролируемый сбой одного правила")

            with patch(
                "app.modules.events.service.get_consumer",
                side_effect=lambda code: (
                    replace(consumer, handler=fail)
                    if code == deliveries[0][1]
                    else get_consumer(code)
                ),
            ):
                checks["first_rule_retry"] = await process(deliveries[0]) == "retry"
            checks["second_rule_independent"] = (
                await process(deliveries[1]) == "delivered" and await count() == 1
            )
            checks["first_rule_recovered"] = (
                await process(deliveries[0]) == "delivered" and await count() == 2
            )
            await process(deliveries[0])
            await process(deliveries[1])
            checks["duplicates_not_repeated"] = await count() == 2
            for path, _ in created[:2]:
                journal = await request("GET", path + "/deliveries")
                checks[path.rsplit("/", 1)[1] + "_own_journal"] = journal["total"] == 1
            assert all(checks.values())
    finally:
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://acceptance",
                headers=headers,
            ) as client:
                for path, identifier in created:
                    value = await client.get(path)
                    value.raise_for_status()
                    setting = value.json()
                    if setting["enabled"]:
                        response = await client.put(
                            path, json={"enabled": False, "expected_version": setting["version"]}
                        )
                        response.raise_for_status()
                    final = await client.get(path)
                    final.raise_for_status()
                    checks[str(identifier) + "_disabled_after_acceptance"] = not final.json()[
                        "enabled"
                    ]
        finally:
            report["rule_ids"] = [str(identifier) for _, identifier in created]
            report["checks_passed"] = sum(checks.values())
            Path(__file__).resolve().parents[2].joinpath(
                "Instructions/P5.3 — Приёмка независимых правил.json"
            ).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            await resolver.dispose()
            await dispose_core_database()
    if not all(checks.values()):
        raise RuntimeError("Приёмка не завершена; проверьте протокол отключения правил.")
    print(json.dumps({"checks_passed": sum(checks.values()), "rules_created": len(created)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Запись после отдельного разрешения")
    asyncio.run(main(parser.parse_args().execute))
