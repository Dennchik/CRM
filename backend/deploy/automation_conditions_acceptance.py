"""Приёмка групп условий в прежней выделенной организации, без новых бизнес-объектов.

Без --execute выполняет только чтение готовности. После разрешения временно
сохраняет и публикует правило; исходная настройка восстанавливается с новой версией.
"""

import argparse
import asyncio
import json
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import dispose_core_database
from app.core.security import create_access_token
from app.core.tenant import TenantContext
from app.modules.activities.models import Activity
from app.modules.audit import service as audit
from app.modules.product_registry import interactions
from app.modules.product_registry import service as products
from app.modules.tasks.models import Task
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from deploy.task_activity_acceptance import BASE, OWNER, TENANT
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
    factory = await resolver.get_background_session_factory(TENANT)
    original = last = None
    checks: dict[str, bool] = {}
    headers = {"Authorization": "Bearer " + create_access_token(OWNER), "X-Tenant-ID": str(TENANT)}

    async def counts():
        async with factory() as session:
            return [
                await session.scalar(
                    select(func.count()).select_from(model).where(model.tenant_id == TENANT)
                )
                for model in (Task, Activity)
            ]

    try:
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8001", headers=headers) as client:

            async def request(method, suffix="", **kwargs):
                response = await client.request(method, BASE + suffix, **kwargs)
                if response.status_code >= 400:
                    raise RuntimeError(
                        f"Приёмочный запрос завершился с кодом {response.status_code}"
                    )
                return response.json()

            initial = await request("GET")
            original = interactions.InteractionState.model_validate(
                {key: initial[key] for key in interactions.InteractionState.model_fields}
            )
            last = initial
            before = await counts()
            tree = {
                "kind": "group",
                "operator": "and",
                "items": [
                    {"kind": "title_contains", "value": "Предложение"},
                    {
                        "kind": "group",
                        "operator": "or",
                        "items": [
                            {"kind": "has_link", "value": "company"},
                            {"kind": "has_link", "value": "deal"},
                        ],
                    },
                ],
            }
            definition = {
                **initial["designer"]["draft"],
                "schema_version": 2,
                "title_contains": "",
                "required_link": "any",
                "conditions": tree,
            }
            for index, (title, links, expected) in enumerate(
                [
                    ("Предложение", ["company"], True),
                    ("ПРЕДЛОЖЕНИЕ", ["deal"], True),
                    ("Предложение", ["company", "deal"], True),
                    ("Предложение", [], False),
                    ("Предложение", ["contact"], False),
                    ("Другая задача", ["company"], False),
                ]
            ):
                value = await request(
                    "POST",
                    "/preview",
                    json={"definition": definition, "title": title, "links": links},
                )
                checks[f"nested_and_or_{index}"] = value["conditions_match"] is expected
            for index, invalid in enumerate(
                [
                    {**definition, "conditions": {"kind": "group", "operator": "or", "items": []}},
                    {**definition, "title_contains": "Неоднозначное условие"},
                    {
                        **definition,
                        "conditions": {
                            "kind": "group",
                            "operator": "xor",
                            "items": [{"kind": "has_link", "value": "company"}],
                        },
                    },
                ]
            ):
                value = await client.post(
                    BASE + "/preview", json={"definition": invalid, "title": "x", "links": []}
                )
                checks[f"invalid_tree_rejected_{index}"] = value.status_code == 422
            last = await request(
                "PUT",
                "/draft",
                json={
                    "expected_draft_version": last["designer"]["draft_version"],
                    "definition": definition,
                },
            )
            checks["draft_keeps_active_rule"] = (
                last["version"] == initial["version"]
                and last["designer"]["published"] == initial["designer"]["published"]
            )
            last = await request(
                "POST",
                "/publish",
                json={
                    "expected_draft_version": last["designer"]["draft_version"],
                    "expected_configuration_version": last["version"],
                },
            )
            checks["publication_keeps_tree"] = last["designer"]["published"]["conditions"] == tree
            checks["publication_keeps_enabled"] = last["enabled"] == initial["enabled"]
            history = await request("GET", "/versions", params={"limit": 100})
            checks["version_history_keeps_tree"] = any(
                row["revision_id"] == last["designer"]["published_revision"]
                and row["definition"]["conditions"] == tree
                for row in history["items"]
            )
            last = await request(
                "PUT",
                "/draft",
                json={
                    "expected_draft_version": last["designer"]["draft_version"],
                    "definition": initial["designer"]["draft"],
                },
            )
            checks["editing_legacy_draft_keeps_published_tree"] = (
                last["designer"]["published"]["conditions"] == tree
            )
            checks["no_new_tasks_or_activities"] = before == await counts()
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
                    await interactions.write_state(
                        session, TenantContext(TENANT, OWNER, "owner"), restored
                    )
                    await audit.record(
                        session,
                        "automation.conditions_acceptance_restored",
                        tenant_id=TENANT,
                        actor_id=OWNER,
                        details={"code": interactions.INTERACTION_CODE},
                    )
                async with factory() as session:
                    persisted = await interactions.get_state(session, TENANT)
                actual_dump, original_dump = persisted.model_dump(), original.model_dump()
                for value in (actual_dump, original_dump):
                    value.pop("version")
                    value["designer"].pop("draft_version")
                checks["original_rules_read_back"] = actual_dump == original_dump
                assert checks["original_rules_read_back"]
        finally:
            report = {
                "tenant_id": str(TENANT),
                "migrations": False,
                "new_business_objects": False,
                "checks": checks,
                "checks_passed": sum(checks.values()),
            }
            target = (
                Path(__file__).resolve().parents[2]
                / "Instructions/P5.3 — Приёмка групп условий.json"
            )
            target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            await resolver.dispose()
            await dispose_core_database()
    print(json.dumps({"checks_passed": sum(checks.values()), "new_business_objects": False}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Запись после отдельного разрешения")
    asyncio.run(main(parser.parse_args().execute))
