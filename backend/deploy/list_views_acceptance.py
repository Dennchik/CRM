"""Приёмка настроек только в существующей отдельной организации, без новых записей пользователей."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from app.core.database import get_core_engine, get_core_session_factory
from app.core.security import create_access_token
from app.platform_core.identity.models import Membership, Organization, User

QA_TENANT = UUID("f43d31eb-9ff4-4afa-84bc-d797bdfba551")


async def run(output: Path, approved: bool, extended: bool = False, defaults: bool = False) -> None:
    if not approved:
        raise ValueError("Требуется отдельное разрешение на миграцию и приёмку и --approved.")
    engine = get_core_engine()
    if (
        engine.url.host not in {"localhost", "127.0.0.1"}
        or engine.url.port != 5434
        or engine.url.database != "crystal_platform_core"
    ):
        raise ValueError("Разрешена только локальная центральная база.")
    async with get_core_session_factory()() as core:
        org = await core.get(Organization, QA_TENANT)
        if org is None or org.slug != "wms-p14-5645c742eb":
            raise ValueError("Приёмочная организация не соответствует плану.")
        actors = (
            await core.execute(
                select(User, Membership.role_code)
                .join(Membership, Membership.user_id == User.id)
                .where(
                    Membership.tenant_id == QA_TENANT,
                    Membership.is_active.is_(True),
                    User.is_active.is_(True),
                )
            )
        ).all()
        owner = next(user.id for user, role in actors if role == "owner")
        admin = next(user.id for user, role in actors if role == "admin")
    result: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat(),
        "tenant_id": str(QA_TENANT),
        "checks": [],
        "passed": False,
        "new_accounts_created": 0,
        "accounts_modified": 0,
    }
    created: list[tuple[str, str, UUID]] = []
    original_preferences: dict[UUID, dict[str, Any]] = {}

    def persist() -> None:
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def check(name: str, condition: bool) -> None:
        result["checks"].append({"name": name, "passed": bool(condition)})
        persist()
        if not condition:
            raise AssertionError(name)

    configuration = {
        "query": {"status": "done", "sort": "updated_at", "dir": "desc", "size": "10"},
        "columns": [
            {"key": "title", "visible": True, "order": 0},
            {"key": "owner_name", "visible": False, "order": 1},
        ],
    }
    prefix = f"Приёмка представлений {uuid4().hex[:10]}"
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8001/api/v1", timeout=30) as client:

        async def call(
            method: str, path: str, actor: UUID = owner, **kwargs: Any
        ) -> httpx.Response:
            headers = {
                "Authorization": f"Bearer {create_access_token(actor)}",
                "X-Tenant-ID": str(QA_TENANT),
            }
            return await client.request(
                method, f"/platform/list-views/{path}", headers=headers, **kwargs
            )

        async def workspace(actor: UUID, payload: dict[str, Any] | None = None) -> httpx.Response:
            return await client.request(
                "get" if payload is None else "put",
                "/platform/workspace-preferences",
                headers={
                    "Authorization": f"Bearer {create_access_token(actor)}",
                    "X-Tenant-ID": str(QA_TENANT),
                },
                json=payload,
            )

        try:
            if defaults:
                for actor in (owner, admin):
                    response = await workspace(actor)
                    if response.status_code != 200:
                        raise ValueError("Личные настройки приёмочного участника недоступны.")
                    layout = response.json()["layout"]
                    previous = layout.get("list_defaults", {}).get("tasks")
                    if previous:
                        available = await call("get", "tasks", actor)
                        if available.status_code != 200 or not any(
                            item["id"] == previous for item in available.json()["items"]
                        ):
                            raise ValueError(
                                "Исходный выбор по умолчанию нельзя восстановить безопасно."
                            )
                    original_preferences[actor] = layout
            response = await call("get", "tasks")
            check("Список представлений доступен владельцу", response.status_code == 200)
            response = await call(
                "post", "tasks", json={"name": prefix, "configuration": configuration}
            )
            check("Личное представление создано", response.status_code == 201)
            personal = response.json()
            created.append(("tasks", personal["id"], owner))
            response = await call("get", "tasks")
            stored = next(
                (item for item in response.json().get("items", []) if item["id"] == personal["id"]),
                None,
            )
            check(
                "Повторное чтение сохраняет условия, порядок и видимость столбцов",
                response.status_code == 200
                and stored is not None
                and stored["configuration"]["query"] == configuration["query"]
                and [
                    {key: column[key] for key in ("key", "visible", "order")}
                    for column in stored["configuration"]["columns"]
                ]
                == configuration["columns"],
            )
            response = await call("get", "tasks", admin)
            check(
                "Администратор не видит чужой личный вариант",
                response.status_code == 200
                and not any(item["id"] == personal["id"] for item in response.json()["items"]),
            )
            response = await call(
                "put",
                f"tasks/{personal['id']}",
                admin,
                json={"name": prefix, "configuration": configuration, "expected_version": 1},
            )
            check("Администратор не изменяет чужой личный вариант", response.status_code == 404)
            response = await call(
                "post", "tasks", json={"name": prefix.upper(), "configuration": configuration}
            )
            check("Повтор названия без учёта регистра отклонён", response.status_code == 409)
            response = await call(
                "post",
                "tasks",
                json={"name": prefix, "scope": "shared", "configuration": configuration},
            )
            check("Общий вариант создан отдельно от личного", response.status_code == 201)
            shared = response.json()
            created.append(("tasks", shared["id"], owner))
            response = await call("get", "tasks", admin)
            check(
                "Общий вариант доступен другому сотруднику",
                response.status_code == 200
                and any(item["id"] == shared["id"] for item in response.json()["items"]),
            )
            payload = {
                "name": prefix + " обновлено",
                "configuration": configuration,
                "expected_version": 1,
            }
            responses = await asyncio.gather(
                call("put", f"tasks/{shared['id']}", json=payload),
                call("put", f"tasks/{shared['id']}", admin, json=payload),
            )
            check(
                "Конкурентное обновление: один успех и один конфликт",
                sorted(r.status_code for r in responses) == [200, 409],
            )
            response = await call("delete", f"tasks/{shared['id']}", params={"expected_version": 1})
            check("Устаревшая версия не удаляет представление", response.status_code == 409)
            response = await call("get", "companies")
            check(
                "Условия другого списка не смешиваются",
                response.status_code == 200
                and not any(item["id"] == personal["id"] for item in response.json()["items"]),
            )
            for resource in ("companies", "contacts", "leads", "deals"):
                response = await call(
                    "post",
                    resource,
                    json={
                        "name": prefix,
                        "configuration": {
                            "query": {"search": "Проверка", "archived": "true"},
                            "columns": [
                                {
                                    "key": "name"
                                    if resource == "companies"
                                    else "full_name"
                                    if resource == "contacts"
                                    else "title",
                                    "visible": True,
                                    "order": 0,
                                }
                            ],
                        },
                    },
                )
                check(f"Представление списка {resource} сохранено", response.status_code == 201)
                created.append((resource, response.json()["id"], owner))
            response = await call(
                "post",
                "tasks",
                json={
                    "name": prefix + " запрещено",
                    "configuration": configuration | {"query": {"tenant_id": str(uuid4())}},
                },
            )
            check("Параметр чужой организации не сохраняется", response.status_code == 422)
            if extended:
                profiles: dict[str, dict[str, str]] = {
                    "activities": {"kind": "call"},
                    "warehouse-warehouses": {
                        "search": "Основной",
                        "sort": "code",
                        "size": "10",
                        "archived": "true",
                    },
                    "warehouse-products": {"search": "Товар", "sort": "detail", "dir": "desc"},
                    "warehouse-balances": {"sort": "available", "size": "20"},
                    "warehouse-movements": {"sort": "quantity", "dir": "desc"},
                    **{
                        f"warehouse-documents-{kind}": {
                            "status": "posted",
                            "sort": "date",
                            "size": "10",
                        }
                        for kind in ("all", "receipt", "issue", "transfer", "adjustment")
                    },
                }
                for resource, conditions in profiles.items():
                    data = {
                        "query": conditions,
                        "columns": [] if resource == "activities" else configuration["columns"],
                    }
                    response = await call(
                        "post", resource, json={"name": prefix, "configuration": data}
                    )
                    check(f"Создание представления {resource}", response.status_code == 201)
                    identifier = response.json()["id"]
                    created.append((resource, identifier, owner))
                    response = await call("get", resource)
                    stored = next(
                        (
                            item
                            for item in response.json().get("items", [])
                            if item["id"] == identifier
                        ),
                        None,
                    )
                    check(
                        f"Повторное чтение условий {resource}",
                        response.status_code == 200
                        and stored is not None
                        and stored["configuration"]["query"] == conditions,
                    )
                for resource, conditions in (
                    ("warehouse-documents-receipt", {"kind": "issue"}),
                    ("warehouse-movements", {"warehouse_id": str(uuid4())}),
                    ("activities", {"kind": "not-a-kind"}),
                ):
                    response = await call(
                        "post",
                        resource,
                        json={
                            "name": prefix + " запрещено",
                            "configuration": {
                                "query": conditions,
                                "columns": []
                                if resource == "activities"
                                else configuration["columns"],
                            },
                        },
                    )
                    check(f"Чужие условия отклонены для {resource}", response.status_code == 422)
            if defaults:
                response = await workspace(owner)
                initial = response.json()
                response = await call(
                    "put",
                    "tasks/default",
                    json={"expected_version": initial["version"], "view_id": personal["id"]},
                )
                check(
                    "Личный вариант выбран по умолчанию",
                    response.status_code == 200
                    and response.json()["layout"]["list_defaults"].get("tasks") == personal["id"],
                )
                owner_version = response.json()["version"]
                response = await workspace(owner)
                check(
                    "Выбор по умолчанию сохраняется при повторном чтении",
                    response.status_code == 200
                    and response.json()["layout"]["list_defaults"].get("tasks") == personal["id"],
                )
                response = await workspace(admin)
                admin_state = response.json()
                check(
                    "Чужой личный выбор не отображается администратору",
                    admin_state["layout"].get("list_defaults", {}).get("tasks") != personal["id"],
                )
                response = await call(
                    "put",
                    "tasks/default",
                    admin,
                    json={"expected_version": admin_state["version"], "view_id": personal["id"]},
                )
                check(
                    "Чужое личное представление нельзя выбрать по умолчанию",
                    response.status_code == 404,
                )
                response = await call(
                    "put",
                    "tasks/default",
                    admin,
                    json={"expected_version": admin_state["version"], "view_id": shared["id"]},
                )
                check(
                    "Общий вариант можно выбрать лично без изменения его состава",
                    response.status_code == 200
                    and response.json()["layout"]["list_defaults"].get("tasks") == shared["id"],
                )
                old_client_layout = {
                    key: value for key, value in initial["layout"].items() if key != "list_defaults"
                }
                old_client_layout["header_hidden"] = ["feed"]
                response = await workspace(
                    owner, {"expected_version": owner_version, "layout": old_client_layout}
                )
                check(
                    "Изменение меню старым клиентом не сбрасывает выбор списков",
                    response.status_code == 200
                    and response.json()["layout"]["list_defaults"].get("tasks") == personal["id"],
                )
                current = response.json()
                response = await call(
                    "put",
                    "tasks/default",
                    json={"expected_version": owner_version, "view_id": None},
                )
                check("Устаревшая версия настроек отклонена", response.status_code == 409)
                response = await call(
                    "put",
                    "tasks/default",
                    json={"expected_version": current["version"], "view_id": None},
                )
                check(
                    "Сброс выбора сохраняет настройки меню",
                    response.status_code == 200
                    and "tasks" not in response.json()["layout"]["list_defaults"]
                    and response.json()["layout"]["header_hidden"] == ["feed"],
                )
                current = response.json()
                default_responses = await asyncio.gather(
                    *[
                        call(
                            "put",
                            "tasks/default",
                            json={"expected_version": current["version"], "view_id": identifier},
                        )
                        for identifier in (personal["id"], shared["id"])
                    ]
                )
                check(
                    "Конкурентный выбор по умолчанию не перезаписывает настройки",
                    sorted(item.status_code for item in default_responses) == [200, 409],
                )
            result["passed"] = True
        finally:
            if defaults:
                restored = []
                for actor, layout in original_preferences.items():
                    response = await workspace(actor)
                    okay = response.status_code == 200
                    if okay:
                        current = response.json()
                        response = await call(
                            "put",
                            "tasks/default",
                            actor,
                            json={
                                "expected_version": current["version"],
                                "view_id": layout.get("list_defaults", {}).get("tasks"),
                            },
                        )
                        okay = response.status_code == 200
                    if okay:
                        response = await workspace(
                            actor,
                            {"expected_version": response.json()["version"], "layout": layout},
                        )
                        okay = response.status_code == 200 and response.json()["layout"] == layout
                    restored.append(okay)
                result["preferences_restored"] = len(restored) == 2 and all(restored)
                result["passed"] = result["passed"] and result["preferences_restored"]
            cleanup = []
            for resource, identifier, actor in reversed(created):
                response = await call("get", resource, actor)
                item = (
                    next(
                        (
                            item
                            for item in response.json().get("items", [])
                            if item["id"] == identifier
                        ),
                        None,
                    )
                    if response.status_code == 200
                    else None
                )
                if item:
                    removed = await call(
                        "delete",
                        f"{resource}/{identifier}",
                        actor,
                        params={"expected_version": item["version"]},
                    )
                    cleanup.append({"view_id": identifier, "removed": removed.status_code == 204})
                else:
                    cleanup.append({"view_id": identifier, "removed": False})
            result["cleanup"] = cleanup
            result["passed"] = result["passed"] and all(item["removed"] for item in cleanup)
            result["completed_at"] = datetime.now(UTC).isoformat()
            persist()
    await engine.dispose()
    print(f"Приёмка представлений: {len(result['checks'])} проверок; результат {result['passed']}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approved", action="store_true")
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--defaults", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.output, args.approved, args.extended, args.defaults))
