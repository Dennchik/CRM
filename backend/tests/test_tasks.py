import uuid
from datetime import date, timedelta

from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.database import get_session_factory
from app.modules.audit.models import AuditLog
from app.modules.tasks.models import TaskTag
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


async def test_task_time_pinning_and_mute(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    first = await client.post("/api/v1/tasks", json={"title": "Альфа"}, headers=headers)
    assert first.status_code == 201
    assert first.json()["time_spent_minutes"] == 0
    assert first.json()["is_pinned"] is False
    assert first.json()["is_muted"] is False

    second = await client.post(
        "/api/v1/tasks",
        json={"title": "Бета", "time_spent_minutes": 125},
        headers=headers,
    )
    assert second.json()["time_spent_minutes"] == 125

    negative = await client.post(
        "/api/v1/tasks",
        json={"title": "Минус", "time_spent_minutes": -1},
        headers=headers,
    )
    assert negative.status_code == 422

    pinned = await client.patch(
        f"/api/v1/tasks/{second.json()['id']}",
        json={"is_pinned": True, "is_muted": True},
        headers=headers,
    )
    assert pinned.status_code == 200
    assert pinned.json()["is_pinned"] is True
    assert pinned.json()["is_muted"] is True

    # Закреплённая задача идёт выше любой сортировки.
    listing = await client.get("/api/v1/tasks?sort_by=title&order=asc", headers=headers)
    titles = [item["title"] for item in listing.json()["items"]]
    assert titles == ["Бета", "Альфа"]

    unpinned = await client.patch(
        f"/api/v1/tasks/{second.json()['id']}",
        json={"is_pinned": False, "is_muted": False},
        headers=headers,
    )
    assert unpinned.json()["is_pinned"] is False
    assert unpinned.json()["is_muted"] is False
    listing = await client.get("/api/v1/tasks?sort_by=title&order=asc", headers=headers)
    titles = [item["title"] for item in listing.json()["items"]]
    assert titles == ["Альфа", "Бета"]


async def test_task_project_and_tags(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    task = await client.post("/api/v1/tasks", json={"title": "Задача"}, headers=headers)
    task_id = task.json()["id"]
    assert task.json()["project_id"] is None
    assert task.json()["tags"] == []

    # Проект: get-or-create по имени без учёта регистра.
    with_project = await client.post(
        f"/api/v1/tasks/{task_id}/project", json={"name": " Сайт "}, headers=headers
    )
    assert with_project.status_code == 200
    assert with_project.json()["project_name"] == "Сайт"
    project_id = with_project.json()["project_id"]

    second_task = await client.post("/api/v1/tasks", json={"title": "Ещё"}, headers=headers)
    reuse = await client.post(
        f"/api/v1/tasks/{second_task.json()['id']}/project",
        json={"name": "сайт"},
        headers=headers,
    )
    assert reuse.json()["project_id"] == project_id

    empty_name = await client.post(
        f"/api/v1/tasks/{task_id}/project", json={"name": "   "}, headers=headers
    )
    assert empty_name.status_code == 422
    assert empty_name.json()["error"]["code"] == "project_name_required"

    cleared = await client.delete(f"/api/v1/tasks/{task_id}/project", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["project_id"] is None

    # Теги: добавление, идемпотентность, удаление.
    tagged = await client.post(
        f"/api/v1/tasks/{task_id}/tags", json={"name": "срочно"}, headers=headers
    )
    assert tagged.status_code == 201
    assert [tag["name"] for tag in tagged.json()] == ["срочно"]
    tag_id = tagged.json()[0]["id"]

    again = await client.post(
        f"/api/v1/tasks/{task_id}/tags", json={"name": "Срочно"}, headers=headers
    )
    assert [tag["name"] for tag in again.json()] == ["срочно"]

    long_tag = await client.post(
        f"/api/v1/tasks/{task_id}/tags", json={"name": "д" * 101}, headers=headers
    )
    assert long_tag.status_code == 422
    assert long_tag.json()["error"]["code"] == "tag_name_invalid"

    removed = await client.delete(f"/api/v1/tasks/{task_id}/tags/{tag_id}", headers=headers)
    assert removed.status_code == 200
    assert removed.json() == []
    missing = await client.delete(f"/api/v1/tasks/{task_id}/tags/{tag_id}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "task_tag_not_found"

    # Удаление задачи снимает связку тегов (каскад).
    await client.post(f"/api/v1/tasks/{task_id}/tags", json={"name": "важно"}, headers=headers)
    assert (await client.delete(f"/api/v1/tasks/{task_id}", headers=headers)).status_code == 204
    async with get_session_factory()() as session:
        leftovers = await session.scalar(select(func.count()).select_from(TaskTag))
    assert leftovers == 0


async def test_task_sorting_by_relations(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    members = await client.get("/api/v1/organizations/members", headers=headers)
    owner_id = members.json()[0]["user_id"]

    await client.post(
        "/api/v1/tasks", json={"title": "Вторая", "owner_id": owner_id}, headers=headers
    )
    first = await client.post("/api/v1/tasks", json={"title": "Первая"}, headers=headers)
    await client.post(
        f"/api/v1/tasks/{first.json()['id']}/project", json={"name": "Альфа"}, headers=headers
    )

    by_owner = await client.get("/api/v1/tasks?sort_by=owner_name&order=asc", headers=headers)
    assert by_owner.status_code == 200
    owners = [item["owner_name"] for item in by_owner.json()["items"]]
    # NULLs в PostgreSQL при asc идут последними.
    assert owners == ["Владелец Организации", None]

    by_project = await client.get("/api/v1/tasks?sort_by=project_name&order=asc", headers=headers)
    assert by_project.json()["items"][0]["project_name"] == "Альфа"

    by_creator = await client.get("/api/v1/tasks?sort_by=creator_name", headers=headers)
    assert by_creator.status_code == 200

    # Сортировка по тегам: первый по имени тег; без тегов — NULLs в конце при asc.
    await client.post(
        f"/api/v1/tasks/{first.json()['id']}/tags", json={"name": "якорь"}, headers=headers
    )
    second_id = (await client.get("/api/v1/tasks?sort_by=title&order=asc", headers=headers)).json()[
        "items"
    ][0]["id"]
    await client.post(f"/api/v1/tasks/{second_id}/tags", json={"name": "анкор"}, headers=headers)
    by_tag = await client.get("/api/v1/tasks?sort_by=tag_name&order=asc", headers=headers)
    assert by_tag.status_code == 200
    tag_order = [item["tags"][0]["name"] for item in by_tag.json()["items"]]
    assert tag_order[0] == "анкор"


async def test_member_avatar_endpoint(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    members = await client.get("/api/v1/organizations/members", headers=headers)
    user_id = members.json()[0]["user_id"]

    # Аватар не загружен — 404.
    missing = await client.get(f"/api/v1/organizations/members/{user_id}/avatar", headers=headers)
    assert missing.status_code == 404

    stranger = await client.get(
        f"/api/v1/organizations/members/{uuid.uuid4()}/avatar", headers=headers
    )
    assert stranger.status_code == 404
    assert stranger.json()["error"]["code"] == "member_not_found"
