import uuid
from datetime import date, timedelta

from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory
from app.modules.audit.models import AuditLog
from tests.test_auth import REGISTER_PAYLOAD


async def _owner(client: AsyncClient) -> tuple[str, str]:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    token = response.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    return token, me.json()["memberships"][0]["tenant_id"]


def _headers(token: str, tenant_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


async def _owner_id(client: AsyncClient, headers: dict[str, str]) -> str:
    members = await client.get("/api/v1/organizations/members", headers=headers)
    return members.json()[0]["user_id"]


async def test_task_crud_and_completed_at(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    owner_id = await _owner_id(client, headers)

    created = await client.post(
        "/api/v1/tasks",
        json={
            "title": "Позвонить клиенту",
            "description": "Обсудить условия",
            "priority": "high",
            "due_date": "2026-12-20",
            "owner_id": owner_id,
        },
        headers=headers,
    )
    assert created.status_code == 201
    task = created.json()
    assert task["status"] == "open"
    assert task["priority"] == "high"
    assert task["owner_name"] == "Владелец Организации"
    assert task["completed_at"] is None
    task_id = task["id"]

    done = await client.patch(f"/api/v1/tasks/{task_id}", json={"status": "done"}, headers=headers)
    assert done.status_code == 200
    assert done.json()["completed_at"] is not None

    reopened = await client.patch(
        f"/api/v1/tasks/{task_id}", json={"status": "in_progress"}, headers=headers
    )
    assert reopened.json()["completed_at"] is None
    assert reopened.json()["title"] == "Позвонить клиенту"

    deleted = await client.delete(f"/api/v1/tasks/{task_id}", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/v1/tasks", headers=headers)).json()["total"] == 0

    async with get_session_factory()() as session:
        actions = list(
            await session.scalars(
                select(AuditLog.action)
                .where(AuditLog.tenant_id == uuid.UUID(tenant_id))
                .order_by(AuditLog.created_at)
            )
        )
    assert "task.created" in actions
    assert "task.updated" in actions
    assert "task.deleted" in actions


async def test_task_links_and_filters(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    pipeline = await client.get("/api/v1/pipelines", headers=headers)
    deal = await client.post(
        "/api/v1/deals",
        json={
            "title": "Контракт",
            "stage_id": pipeline.json()["items"][0]["stages"][0]["id"],
        },
        headers=headers,
    )
    deal_id = deal.json()["id"]

    created = await client.post(
        "/api/v1/tasks",
        json={"title": "Подготовить КП", "deal_id": deal_id, "priority": "low"},
        headers=headers,
    )
    assert created.status_code == 201
    assert created.json()["deal_title"] == "Контракт"

    by_deal = await client.get(f"/api/v1/tasks?deal_id={deal_id}", headers=headers)
    assert by_deal.json()["total"] == 1

    by_priority = await client.get("/api/v1/tasks?priority=high", headers=headers)
    assert by_priority.json()["total"] == 0

    searched = await client.get("/api/v1/tasks?search=КП", headers=headers)
    assert searched.json()["total"] == 1

    bad_status = await client.post(
        "/api/v1/tasks", json={"title": "Тест", "status": "unknown"}, headers=headers
    )
    assert bad_status.status_code == 422

    foreign_deal = await client.post(
        "/api/v1/tasks",
        json={"title": "Тест", "deal_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert foreign_deal.status_code == 404
    assert foreign_deal.json()["error"]["code"] == "deal_not_found"

    foreign_owner = await client.post(
        "/api/v1/tasks",
        json={"title": "Тест", "owner_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert foreign_owner.status_code == 404
    assert foreign_owner.json()["error"]["code"] == "member_not_found"


async def test_task_isolation_and_permissions(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    created = await client.post("/api/v1/tasks", json={"title": "Задача A"}, headers=headers)
    task_id = created.json()["id"]

    other = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "organization_slug": "other-org",
            "email": "other@example.com",
        },
    )
    token_b = other.json()["access_token"]
    me_b = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_b}"})
    headers_b = _headers(token_b, me_b.json()["memberships"][0]["tenant_id"])

    assert (await client.get(f"/api/v1/tasks/{task_id}", headers=headers_b)).status_code == 404
    assert (await client.get("/api/v1/tasks", headers=headers_b)).json()["total"] == 0

    # member может создавать и менять, но не удалять.
    from tests.test_deals import _member_token

    member = await _member_token(tenant_id, "member-tasks@example.com", "member")
    member_headers = _headers(member, tenant_id)
    created_m = await client.post(
        "/api/v1/tasks", json={"title": "Задача участника"}, headers=member_headers
    )
    assert created_m.status_code == 201
    patched = await client.patch(
        f"/api/v1/tasks/{created_m.json()['id']}",
        json={"status": "in_progress"},
        headers=member_headers,
    )
    assert patched.status_code == 200
    deleted = await client.delete(f"/api/v1/tasks/{created_m.json()['id']}", headers=member_headers)
    assert deleted.status_code == 403
    assert deleted.json()["error"]["code"] == "permission_denied"


async def test_task_role_and_multiple_status_filters(client: AsyncClient) -> None:
    from tests.test_deals import _member_token

    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    owner_id = await _owner_id(client, headers)
    member_token = await _member_token(tenant_id, "task-roles@example.com", "member")
    member_headers = _headers(member_token, tenant_id)
    members = (await client.get("/api/v1/organizations/members", headers=headers)).json()
    member_id = next(item["user_id"] for item in members if item["user_id"] != owner_id)

    first = await client.post(
        "/api/v1/tasks",
        json={
            "title": "Задача с участниками",
            "status": "review",
            "owner_id": member_id,
            "helper_ids": [owner_id],
            "observer_ids": [member_id],
            "due_date": (date.today() - timedelta(days=1)).isoformat(),
        },
        headers=headers,
    )
    assert first.status_code == 201
    assert first.json()["creator_id"] == owner_id
    assert first.json()["helper_ids"] == [owner_id]
    assert first.json()["observer_ids"] == [member_id]

    second = await client.post(
        "/api/v1/tasks",
        json={"title": "Отложенная задача", "status": "deferred", "owner_id": owner_id},
        headers=member_headers,
    )
    assert second.status_code == 201

    async def count(query: str, request_headers: dict[str, str]) -> int:
        response = await client.get(f"/api/v1/tasks?{query}", headers=request_headers)
        assert response.status_code == 200
        return response.json()["total"]

    assert await count("roles=doer", member_headers) == 1
    assert await count("roles=helper", headers) == 1
    assert await count("roles=observer", member_headers) == 1
    assert await count("roles=assigner", headers) == 1
    assert await count("roles=doer&roles=assigner", headers) == 2
    assert await count("status=review&status=deferred", headers) == 2
    assert await count("status=review&roles=doer", member_headers) == 1
    assert await count("due_filter=overdue", headers) == 1
    assert await count("due_filter=soon", headers) == 0

    changed = await client.patch(
        f"/api/v1/tasks/{first.json()['id']}",
        json={"helper_ids": [member_id], "observer_ids": []},
        headers=headers,
    )
    assert changed.status_code == 200
    assert changed.json()["helper_ids"] == [member_id]
    assert changed.json()["observer_ids"] == []
    assert await count("roles=helper", headers) == 0

    invalid = await client.post(
        "/api/v1/tasks",
        json={"title": "Чужой помощник", "helper_ids": [str(uuid.uuid4())]},
        headers=headers,
    )
    assert invalid.status_code == 404
