"""Приёмка складского сценария в прежней выделенной организации.

Без --execute — только чтение. После разрешения создаёт приход и сторно,
две прямые связи и четыре активности; исходный остаток и настройка восстанавливаются.
Не создаёт справочники, организации и учётные записи, не применяет миграции.
"""

import argparse
import asyncio
import json
from dataclasses import replace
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
from app.modules.companies.models import Company
from app.modules.deals.models import Deal
from app.modules.events.errors import DeliveryDeferred
from app.modules.events.models import EventDelivery, OutboxEvent
from app.modules.events.registry import get_consumer
from app.modules.events.service import process_delivery
from app.modules.product_registry import interactions
from app.modules.product_registry import service as products
from app.modules.relationships.models import TenantRelationshipPolicy
from app.modules.warehouse.events import publish_document_change
from app.modules.warehouse.models import Warehouse, WarehouseProduct
from app.modules.warehouse.stock_models import StockBalance
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from deploy.task_activity_acceptance import OWNER, TENANT
from deploy.warehouse_p14_preflight import preflight

PROFILE = interactions.WAREHOUSE_PROFILE
BASE = "/api/v1/organizations/current/automations/warehouse-document-activity"


async def main(execute: bool) -> None:
    ready = await preflight(TENANT)
    if not ready.get("ready"):
        raise RuntimeError("Приёмочная организация не готова")
    resolver = create_tenant_database_resolver(get_settings())
    app.state.tenant_database_resolver = resolver
    factory = await resolver.get_background_session_factory(TENANT)
    original = last = None
    document_id = None
    before = None
    checks: dict[str, bool] = {}
    report: dict[str, object] = {"tenant_id": str(TENANT), "migrations": False, "checks": checks}
    worker = "p53-warehouse-" + uuid4().hex[:10]
    context = TenantContext(TENANT, OWNER, "owner")
    delivery_ids = []
    try:
        fixtures = {}
        async with factory() as session:
            for model in (Warehouse, WarehouseProduct, Company, Deal):
                identifier = await session.scalar(
                    select(model.id)
                    .where(model.tenant_id == TENANT, model.archived_at.is_(None))
                    .order_by(model.id)
                    .limit(1)
                )
                if identifier is None:
                    raise RuntimeError("Нет необходимых действующих справочников")
                fixtures[model.__tablename__] = identifier
            policies = list(
                await session.scalars(
                    select(TenantRelationshipPolicy).where(
                        TenantRelationshipPolicy.tenant_id == TENANT,
                        TenantRelationshipPolicy.relation_code.in_(
                            ["warehouse.document_company", "warehouse.document_deal"]
                        ),
                    )
                )
            )
            if len(policies) != 2 or not all(row.is_enabled for row in policies):
                raise RuntimeError("Нужны уже разрешённые связи документов с компанией и сделкой")
        if not execute:
            print(json.dumps({"ready": True, "writes": False}))
            return

        async def balance():
            async with factory() as session:
                value = await session.scalar(
                    select(StockBalance).where(
                        StockBalance.tenant_id == TENANT,
                        StockBalance.warehouse_id == fixtures["warehouses"],
                        StockBalance.product_id == fixtures["warehouse_products"],
                    )
                )
                return (value.on_hand, value.reserved) if value else (0, 0)

        async def activity_count():
            async with factory() as session:
                return await session.scalar(
                    select(func.count())
                    .select_from(Activity)
                    .where(Activity.tenant_id == TENANT, Activity.description.contains(number))
                )

        async def stage(session, task_context, document, operation, reversal_id=None):
            event_id = await publish_document_change(
                session, task_context, document, operation, reversal_id
            )
            await session.flush()
            event = await session.get(OutboxEvent, event_id)
            assert event is not None and event.schema_version == 2
            event.dispatched_at = datetime.now(UTC)
            delivery = EventDelivery(
                event_id=event_id,
                consumer_code=PROFILE.consumer,
                status="pending",
                available_at=datetime.now(UTC) + timedelta(days=1),
            )
            session.add(delivery)
            await session.flush()
            delivery_ids.append(delivery.id)
            return event_id

        async def process(delivery_id):
            async with factory() as session, session.begin():
                delivery = await session.get(EventDelivery, delivery_id, with_for_update=True)
                assert delivery is not None
                delivery.status = "processing"
                delivery.locked_at = datetime.now(UTC)
                delivery.locked_by = worker
                delivery.attempts += 1
            return await process_delivery(
                factory,
                delivery_id=delivery_id,
                worker_id=worker,
                max_attempts=5,
                retry_base_seconds=1,
                retry_max_seconds=30,
                expected_tenant_id=TENANT,
            )

        headers = {
            "Authorization": "Bearer " + create_access_token(OWNER),
            "X-Tenant-ID": str(TENANT),
        }
        before = await balance()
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

            initial = await request("GET", BASE)
            original = interactions.InteractionState.model_validate(
                {key: initial[key] for key in interactions.InteractionState.model_fields}
            )
            last = initial
            last = await request(
                "PUT",
                BASE + "/draft",
                json={
                    "expected_draft_version": last["designer"]["draft_version"],
                    "definition": PROFILE.definition().model_dump(mode="json"),
                },
            )
            last = await request(
                "POST",
                BASE + "/publish",
                json={
                    "expected_draft_version": last["designer"]["draft_version"],
                    "expected_configuration_version": last["version"],
                },
            )
            last = await request(
                "PUT", BASE, json={"enabled": True, "expected_version": last["version"]}
            )
            document = await request(
                "POST",
                "/api/v1/warehouse/documents/from-crm",
                json={
                    "kind": "receipt",
                    "warehouse_id": str(fixtures["warehouses"]),
                    "source": {"entity_type": "company", "entity_id": str(fixtures["companies"])},
                    "comment": "Приёмка P5.3: склад → активность",
                    "lines": [{"product_id": str(fixtures["warehouse_products"]), "quantity": "1"}],
                },
            )
            document_id = document["id"]
            number = document["number"]
            report["document_id"] = document_id
            await request(
                "POST",
                "/api/v1/relationships",
                json={
                    "relation_code": "warehouse.document_deal",
                    "source": {
                        "product_code": "warehouse",
                        "entity_type": "document",
                        "entity_id": document_id,
                    },
                    "target": {
                        "product_code": "crm",
                        "entity_type": "deal",
                        "entity_id": str(fixtures["deals"]),
                    },
                },
            )
            post_key = "p53-post-" + uuid4().hex
            with patch("app.modules.warehouse.stock_service.publish_document_change", stage):
                posted = await request(
                    "POST",
                    f"/api/v1/warehouse/documents/{document_id}/post",
                    json={"expected_version": document["version"]},
                    headers={"Idempotency-Key": post_key},
                )
                repeated = await request(
                    "POST",
                    f"/api/v1/warehouse/documents/{document_id}/post",
                    json={"expected_version": document["version"]},
                    headers={"Idempotency-Key": post_key},
                )
            checks["post_idempotency"] = (
                len(delivery_ids) == 1 and repeated["version"] == posted["version"]
            )
            consumer = get_consumer(PROFILE.consumer)
            assert consumer is not None

            async def unavailable(session, event):
                raise DeliveryDeferred("product_unavailable")

            with patch(
                "app.modules.events.service.get_consumer",
                return_value=replace(consumer, handler=unavailable),
            ):
                checks["unavailable_defers"] = await process(delivery_ids[0]) == "deferred"
            checks["deferred_has_no_activity"] = await activity_count() == 0

            async def rollback(session, event):
                await consumer.handler(session, event)
                raise RuntimeError("Контролируемый откат результата")

            with patch(
                "app.modules.events.service.get_consumer",
                return_value=replace(consumer, handler=rollback),
            ):
                checks["failure_retries"] = await process(delivery_ids[0]) == "retry"
            checks["activity_rollback"] = await activity_count() == 0
            checks["posted_delivered"] = await process(delivery_ids[0]) == "delivered"
            trace = await request("GET", f"{BASE}/deliveries/{delivery_ids[0]}/trace")
            checks["two_posted_targets"] = (
                len(trace["activity_ids"]) == 2 and await activity_count() == 2
            )
            checks["posted_revision"] = (
                trace["revision_id"] == last["designer"]["published_revision"]
            )
            await process(delivery_ids[0])
            checks["duplicate_has_no_new_activity"] = await activity_count() == 2
            with patch("app.modules.warehouse.stock_service.publish_document_change", stage):
                reversal = await request(
                    "POST",
                    f"/api/v1/warehouse/documents/{document_id}/reverse",
                    json={
                        "expected_version": posted["version"],
                        "reason": "Приёмка P5.3: восстановление остатка через сторно",
                    },
                    headers={"Idempotency-Key": "p53-reverse-" + uuid4().hex},
                )
            report["reversal_id"] = reversal["id"]
            checks["two_events"] = len(delivery_ids) == 2
            checks["reversed_delivered"] = await process(delivery_ids[1]) == "delivered"
            trace = await request("GET", f"{BASE}/deliveries/{delivery_ids[1]}/trace")
            checks["four_activities"] = (
                len(trace["activity_ids"]) == 2 and await activity_count() == 4
            )
            checks["stock_restored"] = before == await balance()
            checks["source_reversed"] = (
                await request("GET", f"/api/v1/warehouse/documents/{document_id}")
            )["status"] == "reversed"
            assert all(checks.values()), "Не все проверки пройдены"
    finally:
        try:
            if document_id is not None:
                try:
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url="http://acceptance",
                        headers=headers,
                    ) as cleanup_client:
                        current = await cleanup_client.get(
                            f"/api/v1/warehouse/documents/{document_id}"
                        )
                        current.raise_for_status()
                        data = current.json()
                        if data["status"] == "posted":
                            result = await cleanup_client.post(
                                f"/api/v1/warehouse/documents/{document_id}/reverse",
                                json={
                                    "expected_version": data["version"],
                                    "reason": "Восстановление после прерванной приёмки P5.3",
                                },
                                headers={"Idempotency-Key": f"p53-cleanup-{document_id}"},
                            )
                            result.raise_for_status()
                    checks["stock_restored"] = before == await balance()
                except Exception as error:
                    report["stock_cleanup_error"] = type(error).__name__
                    checks["stock_restored"] = False
            if original is not None and last is not None:
                async with factory() as session, session.begin():
                    await products._lock_tenant_installations(session, TENANT)
                    actual = await interactions.get_state(session, TENANT, PROFILE)
                    if (
                        str(actual.version) != str(last["version"])
                        or actual.designer.draft_version != last["designer"]["draft_version"]
                    ):
                        raise RuntimeError(
                            "Другой оператор изменил настройку; восстановление остановлено"
                        )
                    restored = original.model_copy(
                        update={
                            "version": uuid4(),
                            "designer": original.designer.model_copy(
                                update={"draft_version": actual.designer.draft_version + 1}
                            ),
                        }
                    )
                    await interactions.write_state(session, context, restored, PROFILE)
                    await audit.record(
                        session,
                        "automation.warehouse_acceptance_restored",
                        tenant_id=TENANT,
                        actor_id=OWNER,
                        details={"code": PROFILE.code},
                    )
                async with factory() as session:
                    actual = await interactions.get_state(session, TENANT, PROFILE)
                left, right = actual.model_dump(), original.model_dump()
                for value in (left, right):
                    value.pop("version")
                    value["designer"].pop("draft_version")
                checks["original_setting_read_back"] = left == right
                assert checks["original_setting_read_back"]
        finally:
            if execute:
                report["checks_passed"] = sum(checks.values())
                Path(__file__).resolve().parents[2].joinpath(
                    "Instructions/P5.3 — Приёмка складского сценария.json"
                ).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            await resolver.dispose()
            await dispose_core_database()
    if execute:
        if not all(checks.values()):
            raise RuntimeError("Приёмка не завершена; проверьте протокол восстановления.")
        print(json.dumps({"checks_passed": sum(checks.values())}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Запись после отдельного разрешения")
    asyncio.run(main(parser.parse_args().execute))
