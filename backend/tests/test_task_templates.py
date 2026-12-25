import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.modules.audit.models import AuditLog
from tests.test_auth import REGISTER_PAYLOAD
from tests.test_tasks import _headers, _owner


async def test_task_template_crud_search_and_audit(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    created = await client.post(
        "/api/v1/task-templates",
        json={
            "name": "Звонок клиенту",
            "title": "Позвонить клиенту",
            "description": "Уточнить условия договора",
            "priority": "high",
            "status": "in_progress",
        },
        headers=headers,
    )
    assert created.status_code == 201
    template = created.json()
    assert template["tenant_id"] == tenant_id
    assert template["name"] == "Звонок клиенту"
    assert template["title"] == "Позвонить клиенту"
    assert template["description"] == "Уточнить условия договора"
    assert template["status"] == "in_progress"
    assert template["priority"] == "high"
    template_id = template["id"]

    second = await client.post(
        "/api/v1/task-templates",
        json={"name": "Еженедельный обзор", "title": "Подвести итоги недели"},
        headers=headers,
    )
    assert second.status_code == 201
    assert second.json()["status"] == "open"
    assert second.json()["priority"] == "normal"

    duplicate = await client.post(
        "/api/v1/task-templates",
        json={"name": "Звонок клиенту", "title": "Другое название задачи"},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "task_template_name_taken"

    listing = await client.get("/api/v1/task-templates", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 2
    assert {item["name"] for item in listing.json()["items"]} == {
        "Еженедельный обзор",
        "Звонок клиенту",
    }

    by_name = await client.get("/api/v1/task-templates?search=звонок", headers=headers)
    assert by_name.json()["total"] == 1
    assert by_name.json()["items"][0]["id"] == template_id

    by_title = await client.get("/api/v1/task-templates?search=итоги", headers=headers)
    assert by_title.json()["total"] == 1
    assert by_title.json()["items"][0]["name"] == "Еженедельный обзор"

    missing = await client.get("/api/v1/task-templates?search=неизвестно", headers=headers)
    assert missing.json()["total"] == 0

    detail = await client.get(f"/api/v1/task-templates/{template_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["id"] == template_id

    updated = await client.patch(
        f"/api/v1/task-templates/{template_id}",
        json={
            "name": "Звонок клиенту",
            "title": "Перезвонить клиенту",
            "description": None,
            "priority": "low",
            "status": "deferred",
        },
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Перезвонить клиенту"
    assert updated.json()["description"] is None
    assert updated.json()["priority"] == "low"
    assert updated.json()["status"] == "deferred"

    rename_conflict = await client.patch(
        f"/api/v1/task-templates/{template_id}",
        json={"name": "Еженедельный обзор"},
        headers=headers,
    )
    assert rename_conflict.status_code == 409
    assert rename_conflict.json()["error"]["code"] == "task_template_name_taken"

    deleted = await client.delete(f"/api/v1/task-templates/{template_id}", headers=headers)
    assert deleted.status_code == 204
    gone = await client.get(f"/api/v1/task-templates/{template_id}", headers=headers)
    assert gone.status_code == 404
    assert gone.json()["error"]["code"] == "task_template_not_found"

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(
                    AuditLog.tenant_id == uuid.UUID(tenant_id),
                    AuditLog.action.like("task_template.%"),
                )
                .order_by(AuditLog.created_at)
            )
        )
    assert actions == [
        "task_template.created",
        "task_template.created",
        "task_template.updated",
        "task_template.deleted",
    ]


async def test_task_template_validation(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    assert (
        await client.post(
            "/api/v1/task-templates", json={"name": "Без названия задачи"}, headers=headers
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/task-templates", json={"name": "   ", "title": "Задача"}, headers=headers
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/task-templates",
            json={"name": "Статус", "title": "Задача", "status": "unknown"},
            headers=headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            "/api/v1/task-templates",
            json={"name": "Приоритет", "title": "Задача", "priority": "urgent"},
            headers=headers,
        )
    ).status_code == 422

    blank_description = await client.post(
        "/api/v1/task-templates",
        json={"name": "Пустое описание", "title": "  Задача  ", "description": "   "},
        headers=headers,
    )
    assert blank_description.status_code == 201
    assert blank_description.json()["title"] == "Задача"
    assert blank_description.json()["description"] is None
    template_id = blank_description.json()["id"]

    blank_title = await client.patch(
        f"/api/v1/task-templates/{template_id}", json={"title": "  "}, headers=headers
    )
    assert blank_title.status_code == 422
    null_name = await client.patch(
        f"/api/v1/task-templates/{template_id}", json={"name": None}, headers=headers
    )
    assert null_name.status_code == 422


async def test_task_template_isolation_and_permissions(client: AsyncClient) -> None:
    from tests.test_deals import _member_token

    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    created = await client.post(
        "/api/v1/task-templates",
        json={"name": "Шаблон организации", "title": "Задача организации"},
        headers=headers,
    )
    template_id = created.json()["id"]

    other = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "organization_slug": "other-templates-org",
            "email": "other-templates@example.com",
        },
    )
    token_b = other.json()["access_token"]
    me_b = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_b}"})
    headers_b = _headers(token_b, me_b.json()["memberships"][0]["tenant_id"])

    assert (await client.get("/api/v1/task-templates", headers=headers_b)).json()["total"] == 0
    assert (
        await client.get(f"/api/v1/task-templates/{template_id}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/task-templates/{template_id}",
            json={"title": "Чужая правка"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/task-templates/{template_id}", headers=headers_b)
    ).status_code == 404
    # Чужой шаблон не занимает имя в другой организации.
    assert (
        await client.post(
            "/api/v1/task-templates",
            json={"name": "Шаблон организации", "title": "Свой шаблон"},
            headers=headers_b,
        )
    ).status_code == 201

    member = await _member_token(tenant_id, "member-templates@example.com", "member")
    member_headers = _headers(member, tenant_id)
    member_list = await client.get("/api/v1/task-templates", headers=member_headers)
    assert member_list.status_code == 200
    assert member_list.json()["total"] == 1
    member_created = await client.post(
        "/api/v1/task-templates",
        json={"name": "Шаблон участника", "title": "Задача участника"},
        headers=member_headers,
    )
    assert member_created.status_code == 201
    member_updated = await client.patch(
        f"/api/v1/task-templates/{member_created.json()['id']}",
        json={"priority": "high"},
        headers=member_headers,
    )
    assert member_updated.status_code == 200
    member_deleted = await client.delete(
        f"/api/v1/task-templates/{member_created.json()['id']}", headers=member_headers
    )
    assert member_deleted.status_code == 403
    assert member_deleted.json()["error"]["code"] == "permission_denied"
