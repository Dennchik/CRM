from uuid import UUID

from httpx import AsyncClient

from app.core.database import get_session_factory
from app.modules.audit import service as audit_service
from tests.test_auth import REGISTER_PAYLOAD


async def _owner_with_events(client: AsyncClient) -> dict[str, str]:
    response = await client.post("/api/v1/auth/register", json=REGISTER_PAYLOAD)
    token = response.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    tenant_id = me.json()["memberships"][0]["tenant_id"]
    user_id = me.json()["id"]
    # События входа пишутся без tenant_id (до выбора организации),
    # поэтому tenant-журнал дополняем записями напрямую.
    async with get_session_factory()() as session:
        await audit_service.record(
            session, "a.test_event", actor_id=UUID(user_id), tenant_id=UUID(tenant_id)
        )
        await audit_service.record(
            session, "b.test_event", actor_id=UUID(user_id), tenant_id=UUID(tenant_id)
        )
        await session.commit()
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": tenant_id}


async def test_list_contract_and_pagination(client: AsyncClient) -> None:
    headers = await _owner_with_events(client)

    first = await client.get("/api/v1/audit/logs?limit=1&offset=0", headers=headers)
    assert first.status_code == 200
    body = first.json()
    assert set(body) == {"items", "total", "limit", "offset"}
    assert body["limit"] == 1
    assert body["offset"] == 0
    assert body["total"] == 3
    assert len(body["items"]) == 1

    second = await client.get("/api/v1/audit/logs?limit=1&offset=1", headers=headers)
    assert second.status_code == 200
    other = second.json()
    assert other["total"] == 3
    assert other["items"][0]["id"] != body["items"][0]["id"]


async def test_sorting_whitelist_and_order(client: AsyncClient) -> None:
    headers = await _owner_with_events(client)

    asc = await client.get("/api/v1/audit/logs?sort_by=action&order=asc", headers=headers)
    assert asc.status_code == 200
    actions = [item["action"] for item in asc.json()["items"]]
    assert actions == sorted(actions)

    desc = await client.get("/api/v1/audit/logs?sort_by=action&order=desc", headers=headers)
    assert desc.status_code == 200
    actions_desc = [item["action"] for item in desc.json()["items"]]
    assert actions_desc == sorted(actions_desc, reverse=True)

    bad_field = await client.get("/api/v1/audit/logs?sort_by=details", headers=headers)
    assert bad_field.status_code == 422
    assert bad_field.json()["error"]["code"] == "invalid_sort"

    bad_order = await client.get("/api/v1/audit/logs?order=sideways", headers=headers)
    assert bad_order.status_code == 422
    assert bad_order.json()["error"]["code"] == "validation_error"


async def test_action_filter(client: AsyncClient) -> None:
    headers = await _owner_with_events(client)

    response = await client.get("/api/v1/audit/logs?action=a.test_event", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert all(item["action"] == "a.test_event" for item in body["items"])
