"""Приёмка конструктора только в существующей выделенной локальной организации.

Без --execute выполняет только проверку готовности. Запись требует разрешения:
четыре задачи, одна активность, публикации и аудит. Данные не удаляются.
Исходные правила и включённость восстанавливаются с новой защитной версией.
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import dispose_core_database
from app.core.security import create_access_token
from app.core.tenant import TenantContext
from app.main import app
from app.modules.activities.models import Activity
from app.modules.audit import service as audit
from app.modules.events.models import EventDelivery, OutboxEvent
from app.modules.events.service import process_delivery
from app.modules.product_registry import interactions
from app.modules.product_registry import service as products
from app.modules.tasks.events import publish_task_completion
from app.platform_core.automations.designer_contracts import ProcessDefinition
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from deploy.task_activity_acceptance import BASE, COMPANY, OWNER, TENANT
from deploy.warehouse_p14_preflight import preflight


async def main(execute: bool) -> None:
    readiness = await preflight(TENANT)
    if not readiness.get("ready"):
        raise RuntimeError("Приёмочная организация не готова")
    if not execute:
        print(json.dumps({"ready": True, "writes": False, "tenant_id": str(TENANT)}))
        await dispose_core_database()
        return
    resolver = create_tenant_database_resolver(get_settings())
    app.state.tenant_database_resolver = resolver
    factory = await resolver.get_background_session_factory(TENANT)
    context = TenantContext(TENANT, OWNER, "owner")
    worker = "p53-acceptance-" + uuid4().hex[:10]
    prefix = "P5.3 " + uuid4().hex[:10]
    report: dict[str, object] = {"tenant_id": str(TENANT), "migrations": False, "checks": {}}
    checks = report["checks"]
    assert isinstance(checks, dict)
    task_ids: list[str] = []
    original = None
    last = None

    async def stage_completion(session, task_context, task):
        event_id = await publish_task_completion(session, task_context, task)
        await session.flush()
        event = await session.get(OutboxEvent, event_id)
        assert event is not None
        event.dispatched_at = datetime.now(UTC)
        session.add(
            EventDelivery(
                event_id=event_id,
                consumer_code=interactions.CONSUMER_CODE,
                status="pending",
                available_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
        return event_id

    headers = {"Authorization": "Bearer " + create_access_token(OWNER), "X-Tenant-ID": str(TENANT)}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://acceptance", headers=headers
        ) as client:

            async def request(method, path, **kwargs):
                response = await client.request(method, path, **kwargs)
                if response.status_code >= 400:
                    raise RuntimeError(
                        f"Приёмочный запрос завершился с кодом {response.status_code}"
                    )
                return response.json()

            async def save(definition):
                nonlocal last
                last = await request(
                    "PUT",
                    BASE + "/draft",
                    json={
                        "expected_draft_version": last["designer"]["draft_version"],
                        "definition": definition,
                    },
                )

            async def publish():
                nonlocal last
                last = await request(
                    "POST",
                    BASE + "/publish",
                    json={
                        "expected_draft_version": last["designer"]["draft_version"],
                        "expected_configuration_version": last["version"],
                    },
                )

            async def complete(title):
                task = await request(
                    "POST", "/api/v1/tasks", json={"title": title, "company_id": COMPANY}
                )
                task_ids.append(task["id"])
                with patch("app.modules.tasks.service.publish_task_completion", stage_completion):
                    await request("PATCH", f"/api/v1/tasks/{task['id']}", json={"status": "done"})
                async with factory() as session:
                    delivery_id = await session.scalar(
                        select(EventDelivery.id)
                        .join(OutboxEvent, OutboxEvent.id == EventDelivery.event_id)
                        .where(
                            OutboxEvent.tenant_id == TENANT,
                            OutboxEvent.payload["task_id"].astext == task["id"],
                            EventDelivery.consumer_code == interactions.CONSUMER_CODE,
                        )
                    )
                assert delivery_id is not None
                return delivery_id

            async def process(delivery_id):
                async with factory() as session, session.begin():
                    delivery = await session.get(EventDelivery, delivery_id, with_for_update=True)
                    assert delivery is not None
                    delivery.status = "processing"
                    delivery.locked_at = datetime.now(UTC)
                    delivery.locked_by = worker
                    delivery.attempts += 1
                assert (
                    await process_delivery(
                        factory,
                        delivery_id=delivery_id,
                        worker_id=worker,
                        max_attempts=3,
                        retry_base_seconds=1,
                        retry_max_seconds=30,
                        expected_tenant_id=TENANT,
                    )
                    == "delivered"
                )
                return await request("GET", f"{BASE}/deliveries/{delivery_id}/trace")

            initial = await request("GET", BASE)
            original = interactions.InteractionState.model_validate(
                {key: initial[key] for key in interactions.InteractionState.model_fields}
            )
            last = initial
            definition = ProcessDefinition(
                title_contains=prefix, required_link="company", targets=["company"]
            ).model_dump(mode="json")
            await save(definition)
            checks["draft_does_not_change_runtime"] = (
                last["version"] == initial["version"] and last["enabled"] == initial["enabled"]
            )
            conflict = await client.put(
                BASE + "/draft",
                json={
                    "expected_draft_version": last["designer"]["draft_version"] - 1,
                    "definition": definition,
                },
            )
            checks["stale_draft_rejected"] = conflict.status_code == 409
            preview = await request(
                "POST",
                BASE + "/preview",
                json={"definition": definition, "title": prefix, "links": ["company"]},
            )
            checks["preview_matches"] = preview["would_create_activity"]
            await publish()
            checks["publication_keeps_enabled"] = last["enabled"] == initial["enabled"]
            last = await request(
                "PUT", BASE, json={"enabled": True, "expected_version": last["version"]}
            )
            first = await complete(prefix + " подходящая")
            trace = await process(first)
            checks["created_with_revision"] = (
                trace["outcome"] == "created"
                and trace["revision_id"] == last["designer"]["published_revision"]
            )
            again = await process(first)
            checks["duplicate_not_repeated"] = (
                again["activity_id"] == trace["activity_id"]
                and again["attempts"][-1]["outcome"] == "duplicate"
            )
            rejected = await process(await complete("Условия не совпадают " + prefix[::-1]))
            checks["condition_skipped"] = rejected["reason"] == "conditions_not_met"
            late = await complete(prefix + " прежняя версия")
            definition["targets"] = ["deal"]
            await save(definition)
            await publish()
            skipped = await process(late)
            checks["old_generation_skipped"] = skipped["reason"] == "configuration_changed"
            empty = await process(await complete(prefix + " без выбранной цели"))
            checks["unselected_target_skipped"] = empty["reason"] == "no_available_targets"
            versions = await request("GET", BASE + "/versions", params={"limit": 100})
            checks["published_history"] = any(
                row["revision_id"] == last["designer"]["published_revision"]
                for row in versions["items"]
            )
            async with factory() as session:
                count = await session.scalar(
                    select(func.count())
                    .select_from(Activity)
                    .where(Activity.tenant_id == TENANT, Activity.description.contains(prefix))
                )
            checks["one_activity"] = count == 1
            report["task_ids"] = task_ids
            assert all(checks.values()), "Не все проверки пройдены"
    finally:
        try:
            if original is not None and last is not None:
                async with factory() as session, session.begin():
                    await products._lock_tenant_installations(session, TENANT)
                    actual = await interactions.get_state(session, TENANT)
                    if (
                        str(actual.version) != str(last["version"])
                        or actual.designer.draft_version != last["designer"]["draft_version"]
                    ):
                        raise RuntimeError(
                            "Настройка изменена другим оператором; "
                            "автоматическое восстановление остановлено"
                        )
                    restored = original.model_copy(
                        update={
                            "version": uuid4(),
                            "designer": original.designer.model_copy(
                                update={"draft_version": actual.designer.draft_version + 1}
                            ),
                        }
                    )
                    await interactions.write_state(session, context, restored)
                    await audit.record(
                        session,
                        "automation.acceptance_restored",
                        tenant_id=TENANT,
                        actor_id=OWNER,
                        details={"code": interactions.INTERACTION_CODE},
                    )
                    checks["original_rules_restored"] = True
        finally:
            report["checks_passed"] = sum(value is True for value in checks.values())
            report["task_ids"] = task_ids
            target = (
                Path(__file__).resolve().parents[2]
                / "Instructions/P5.3 — Локальная приёмка конструктора.json"
            )
            target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            await resolver.dispose()
            await dispose_core_database()
    print(
        json.dumps(
            {"checks_passed": report["checks_passed"], "tasks_created": len(task_ids)},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute", action="store_true", help="Выполнить запись после отдельного разрешения"
    )
    asyncio.run(main(parser.parse_args().execute))
