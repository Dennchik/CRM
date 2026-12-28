import asyncio
import uuid
from dataclasses import replace

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, func, select

from app.core.database import get_session_factory
from app.modules.relationships.definitions import DEFINITIONS
from app.modules.relationships.models import (
    ProductRelationship,
    RelationshipLifecycleEvent,
    TenantRelationshipPolicy,
)
from app.modules.relationships.providers import PROVIDERS
from app.modules.relationships.schemas import EntityPreview
from tests.test_auth import REGISTER_PAYLOAD
from tests.test_deals import _headers, _owner


async def _deal(client: AsyncClient, headers: dict[str, str], title: str) -> dict:
    pipelines = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipelines.json()["items"][0]["stages"][0]["id"]
    response = await client.post(
        "/api/v1/deals",
        json={"title": title, "stage_id": stage_id},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


async def _task(client: AsyncClient, headers: dict[str, str], title: str) -> dict:
    response = await client.post(
        "/api/v1/tasks",
        json={"title": title},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


async def test_relationship_policy_defaults_and_owner_can_enable(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    policies = await client.get("/api/v1/relationship-policies", headers=headers)
    assert policies.status_code == 200
    values = {item["relation_code"]: item["is_enabled"] for item in policies.json()}
    assert values["tasks.task_deal_context"] is True
    assert values["tasks.task_related_to_deal"] is False

    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200
    assert enabled.json() == {
        "relation_code": "tasks.task_related_to_deal",
        "is_enabled": True,
    }

    disabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": False},
        headers=headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_enabled"] is False


async def test_member_cannot_change_relationship_policy(client: AsyncClient) -> None:
    from tests.test_deals import _member_token

    token, tenant_id = await _owner(client)
    member_token = await _member_token(tenant_id, "relationship-member@example.com", "member")
    member_headers = _headers(member_token, tenant_id)

    response = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=member_headers,
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"

    task = await _task(client, member_headers, "Задача участника")
    definitions = await client.get(
        "/api/v1/relationship-definitions",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=member_headers,
    )
    assert definitions.status_code == 200
    generic = next(
        item for item in definitions.json() if item["relation_code"] == "tasks.task_related_to_deal"
    )
    assert generic["can_manage"] is True
    assert generic["can_manage_policy"] is False


async def test_generic_relationship_is_bidirectionally_readable_and_soft_deleted(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    task = await _task(client, headers, "Подготовить предложение")
    deal = await _deal(client, headers, "Поставка оборудования")

    disabled_create = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
        },
        headers=headers,
    )
    assert disabled_create.status_code == 403
    assert disabled_create.json()["error"]["code"] == "relationship_policy_denied"

    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200

    payload = {
        "relation_code": "tasks.task_related_to_deal",
        "source": {
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        "target": {
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
        },
    }
    created = await client.post("/api/v1/relationships", json=payload, headers=headers)
    assert created.status_code == 201
    relationship = created.json()
    assert relationship["source"]["display_name"] == task["title"]
    assert relationship["target"]["display_name"] == deal["title"]
    assert relationship["relation_code"] == "tasks.task_related_to_deal"

    by_task = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert by_task.status_code == 200
    assert by_task.json()["total"] == 1
    assert by_task.json()["items"][0]["id"] == relationship["id"]

    by_deal = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
            "direction": "incoming",
        },
        headers=headers,
    )
    assert by_deal.status_code == 200
    assert by_deal.json()["total"] == 1
    assert by_deal.json()["items"][0]["id"] == relationship["id"]

    disabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": False},
        headers=headers,
    )
    assert disabled.status_code == 200
    hidden = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert hidden.status_code == 200
    assert hidden.json()["total"] == 0

    reenabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert reenabled.status_code == 200

    duplicate = await client.post("/api/v1/relationships", json=payload, headers=headers)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "relationship_duplicate"

    deleted = await client.delete(
        f"/api/v1/relationships/{relationship['id']}",
        headers=headers,
    )
    assert deleted.status_code == 204

    empty = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert empty.status_code == 200
    assert empty.json()["total"] == 0

    recreated = await client.post("/api/v1/relationships", json=payload, headers=headers)
    assert recreated.status_code == 201
    assert recreated.json()["id"] != relationship["id"]


async def test_relationship_rejects_cross_tenant_endpoint_and_unknown_type(
    client: AsyncClient,
) -> None:
    token_a, tenant_a = await _owner(client)
    headers_a = _headers(token_a, tenant_a)
    task = await _task(client, headers_a, "Задача организации A")

    other = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "organization_slug": "relationship-other-org",
            "email": "relationship-other@example.com",
        },
    )
    token_b = other.json()["access_token"]
    me_b = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    tenant_b = me_b.json()["memberships"][0]["tenant_id"]
    headers_b = _headers(token_b, tenant_b)
    deal_b = await _deal(client, headers_b, "Сделка организации B")

    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers_a,
    )
    cross_tenant = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal_b["id"],
            },
        },
        headers=headers_a,
    )
    assert cross_tenant.status_code == 404
    assert cross_tenant.json()["error"]["code"] == "relationship_endpoint_not_found"

    foreign_read = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers_b,
    )
    assert foreign_read.status_code == 404
    assert foreign_read.json()["error"]["code"] == "relationship_endpoint_not_found"

    unknown = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "unknown.link",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": str(uuid.uuid4()),
            },
        },
        headers=headers_a,
    )
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "relationship_definition_not_found"


async def test_relationship_metadata_is_restricted_by_definition(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    task = await _task(client, headers, "Задача")
    deal = await _deal(client, headers, "Сделка")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )

    response = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
            "metadata": {"arbitrary": "value"},
        },
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "relationship_metadata_invalid"


async def test_typed_task_deal_relationship_uses_existing_fk_and_is_bidirectional(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Сделка-контекст")
    task_response = await client.post(
        "/api/v1/tasks",
        json={"title": "Основная задача", "deal_id": deal["id"]},
        headers=headers,
    )
    assert task_response.status_code == 201
    task = task_response.json()

    by_deal = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
        },
        headers=headers,
    )
    assert by_deal.status_code == 200
    assert by_deal.json()["total"] == 1
    relation = by_deal.json()["items"][0]
    assert relation["id"] is None
    assert relation["storage"] == "typed"
    assert relation["relation_code"] == "tasks.task_deal_context"
    assert relation["source"]["entity_id"] == deal["id"]
    assert relation["target"]["entity_id"] == task["id"]

    by_task = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
            "direction": "incoming",
        },
        headers=headers,
    )
    assert by_task.status_code == 200
    assert by_task.json()["total"] == 1
    assert by_task.json()["items"][0]["relation_code"] == "tasks.task_deal_context"

    definitions = await client.get(
        "/api/v1/relationship-definitions",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert definitions.status_code == 200
    codes = {item["relation_code"] for item in definitions.json()}
    assert "tasks.task_deal_context" in codes
    assert "tasks.task_related_to_deal" in codes
    definitions_by_code = {item["relation_code"]: item for item in definitions.json()}
    assert definitions_by_code["tasks.task_deal_context"]["can_manage"] is True
    assert definitions_by_code["tasks.task_deal_context"]["can_manage_policy"] is True
    assert definitions_by_code["tasks.task_related_to_deal"]["can_manage"] is True
    assert definitions_by_code["tasks.task_related_to_deal"]["can_manage_policy"] is True


async def test_relationship_list_filters_relation_code_and_paginates_mixed_storage(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Сделка для смешанной выборки")
    tasks = []
    for title in ("Первая задача", "Вторая задача"):
        response = await client.post(
            "/api/v1/tasks",
            json={"title": title, "deal_id": deal["id"]},
            headers=headers,
        )
        assert response.status_code == 201
        tasks.append(response.json())

    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200
    generic = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": tasks[0]["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
        },
        headers=headers,
    )
    assert generic.status_code == 201

    params = {
        "product_code": "crm",
        "entity_type": "deal",
        "entity_id": deal["id"],
        "direction": "both",
    }
    all_relations = await client.get(
        "/api/v1/relationships",
        params=params,
        headers=headers,
    )
    assert all_relations.status_code == 200
    assert all_relations.json()["total"] == 3
    assert {item["storage"] for item in all_relations.json()["items"]} == {"typed", "generic"}

    typed = await client.get(
        "/api/v1/relationships",
        params={**params, "relation_code": "tasks.task_deal_context"},
        headers=headers,
    )
    assert typed.status_code == 200
    assert typed.json()["total"] == 2
    assert all(item["storage"] == "typed" for item in typed.json()["items"])

    generic_only = await client.get(
        "/api/v1/relationships",
        params={**params, "relation_code": "tasks.task_related_to_deal"},
        headers=headers,
    )
    assert generic_only.status_code == 200
    assert generic_only.json()["total"] == 1
    assert all(item["storage"] == "generic" for item in generic_only.json()["items"])

    first_page = await client.get(
        "/api/v1/relationships",
        params={**params, "limit": 2, "offset": 0},
        headers=headers,
    )
    second_page = await client.get(
        "/api/v1/relationships",
        params={**params, "limit": 2, "offset": 2},
        headers=headers,
    )
    assert first_page.status_code == second_page.status_code == 200
    assert first_page.json()["total"] == second_page.json()["total"] == 3
    assert len(first_page.json()["items"]) == 2
    assert len(second_page.json()["items"]) == 1
    first_ids = {
        (item["relation_code"], item["source"]["entity_id"], item["target"]["entity_id"])
        for item in first_page.json()["items"]
    }
    second_ids = {
        (item["relation_code"], item["source"]["entity_id"], item["target"]["entity_id"])
        for item in second_page.json()["items"]
    }
    assert first_ids.isdisjoint(second_ids)


async def test_concurrent_duplicate_relationship_creation_returns_conflict(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    task = await _task(client, headers, "Одна задача")
    deal = await _deal(client, headers, "Одна сделка")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    payload = {
        "relation_code": "tasks.task_related_to_deal",
        "source": {
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        "target": {
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
        },
    }

    responses = await asyncio.gather(
        client.post("/api/v1/relationships", json=payload, headers=headers),
        client.post("/api/v1/relationships", json=payload, headers=headers),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["error"]["code"] == "relationship_duplicate"

    listed = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


async def test_relationship_cardinality_is_enforced_under_concurrency(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Сделка с ограниченной кратностью")
    first_task = await _task(client, headers, "Первый источник")
    second_task = await _task(client, headers, "Второй источник")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )

    code = "tasks.task_related_to_deal"
    monkeypatch.setitem(DEFINITIONS, code, replace(DEFINITIONS[code], target_max=1))

    def payload(task_id: str) -> dict:
        return {
            "relation_code": code,
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task_id,
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
        }

    responses = await asyncio.gather(
        client.post(
            "/api/v1/relationships",
            json=payload(first_task["id"]),
            headers=headers,
        ),
        client.post(
            "/api/v1/relationships",
            json=payload(second_task["id"]),
            headers=headers,
        ),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["error"]["code"] == "relationship_cardinality_exceeded"


async def test_relationship_create_rolls_back_when_audit_recording_fails(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    task = await _task(client, headers, "Задача для rollback")
    deal = await _deal(client, headers, "Сделка для rollback")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )

    async def fail_audit(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Искусственная ошибка аудита для проверки rollback.")

    monkeypatch.setattr("app.modules.relationships.service.audit_service.record", fail_audit)
    with pytest.raises(RuntimeError, match="проверки rollback"):
        await client.post(
            "/api/v1/relationships",
            json={
                "relation_code": "tasks.task_related_to_deal",
                "source": {
                    "product_code": "tasks",
                    "entity_type": "task",
                    "entity_id": task["id"],
                },
                "target": {
                    "product_code": "crm",
                    "entity_type": "deal",
                    "entity_id": deal["id"],
                },
            },
            headers=headers,
        )

    monkeypatch.undo()
    listed = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


async def test_relationship_access_checks_view_and_manage_for_both_endpoints(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    task = await _task(client, headers, "Задача с проверкой доступа")
    deal = await _deal(client, headers, "Сделка с проверкой доступа")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    payload = {
        "relation_code": "tasks.task_related_to_deal",
        "source": {
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        "target": {
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
        },
    }

    for endpoint in (("tasks", "task"), ("crm", "deal")):
        provider = PROVIDERS[endpoint]
        monkeypatch.setattr(provider, "can_manage", lambda _role_code: False)
        response = await client.post("/api/v1/relationships", json=payload, headers=headers)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "relationship_endpoint_forbidden"
        monkeypatch.undo()

    created = await client.post("/api/v1/relationships", json=payload, headers=headers)
    assert created.status_code == 201

    for endpoint, root in (
        (("tasks", "task"), ("crm", "deal", deal["id"])),
        (("crm", "deal"), ("tasks", "task", task["id"])),
    ):
        provider = PROVIDERS[endpoint]
        monkeypatch.setattr(provider, "can_view", lambda _role_code: False)
        response = await client.get(
            "/api/v1/relationships",
            params={
                "product_code": root[0],
                "entity_type": root[1],
                "entity_id": root[2],
            },
            headers=headers,
        )
        assert response.status_code == 200
        assert response.json()["total"] == 0
        monkeypatch.undo()


async def test_missing_relationship_policy_defaults_to_deny(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    task = await _task(client, headers, "Задача без политики")
    deal = await _deal(client, headers, "Сделка без политики")

    async with get_session_factory()() as session:
        await session.execute(
            delete(TenantRelationshipPolicy).where(
                TenantRelationshipPolicy.tenant_id == uuid.UUID(tenant_id),
                TenantRelationshipPolicy.relation_code == "tasks.task_related_to_deal",
            )
        )
        await session.commit()

    response = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
        },
        headers=headers,
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "relationship_policy_denied"


async def test_typed_crm_task_relationships_use_existing_domain_storage(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    company_response = await client.post(
        "/api/v1/companies", json={"name": "Компания typed"}, headers=headers
    )
    contact_response = await client.post(
        "/api/v1/contacts", json={"full_name": "Контакт typed"}, headers=headers
    )
    assert company_response.status_code == contact_response.status_code == 201
    company = company_response.json()
    contact = contact_response.json()

    lead_response = await client.post(
        "/api/v1/leads",
        json={
            "title": "Лид typed",
            "company_id": company["id"],
            "contact_id": contact["id"],
        },
        headers=headers,
    )
    assert lead_response.status_code == 201
    lead = lead_response.json()

    deal_response = await client.post(
        "/api/v1/deals",
        json={
            "title": "Сделка typed",
            "stage_id": (await client.get("/api/v1/pipelines", headers=headers)).json()["items"][0][
                "stages"
            ][0]["id"],
            "company_id": company["id"],
            "contact_id": contact["id"],
            "lead_id": lead["id"],
        },
        headers=headers,
    )
    assert deal_response.status_code == 201
    deal = deal_response.json()

    task_response = await client.post(
        "/api/v1/tasks",
        json={
            "title": "Задача typed",
            "deal_id": deal["id"],
            "company_id": company["id"],
            "contact_id": contact["id"],
            "lead_id": lead["id"],
        },
        headers=headers,
    )
    assert task_response.status_code == 201
    task = task_response.json()

    link_response = await client.post(
        f"/api/v1/contacts/{contact['id']}/companies",
        json={"company_id": company["id"], "role": "Директор"},
        headers=headers,
    )
    assert link_response.status_code == 201

    expected_codes = {
        "crm": {
            "deal": {
                "crm.deal_company",
                "crm.deal_contact",
                "crm.deal_lead",
                "tasks.task_deal_context",
            },
            "company": {
                "crm.deal_company",
                "tasks.task_company",
                "crm.lead_company",
                "crm.contact_company",
            },
            "contact": {
                "crm.deal_contact",
                "tasks.task_contact",
                "crm.lead_contact",
                "crm.contact_company",
            },
            "lead": {
                "crm.deal_lead",
                "tasks.task_lead",
                "crm.lead_company",
                "crm.lead_contact",
            },
        },
        "tasks": {
            "task": {
                "tasks.task_deal_context",
                "tasks.task_company",
                "tasks.task_contact",
                "tasks.task_lead",
            }
        },
    }
    entity_ids = {
        ("crm", "deal"): deal["id"],
        ("crm", "company"): company["id"],
        ("crm", "contact"): contact["id"],
        ("crm", "lead"): lead["id"],
        ("tasks", "task"): task["id"],
    }

    for product_code, entity_types in expected_codes.items():
        for entity_type, codes in entity_types.items():
            response = await client.get(
                "/api/v1/relationships",
                params={
                    "product_code": product_code,
                    "entity_type": entity_type,
                    "entity_id": entity_ids[(product_code, entity_type)],
                },
                headers=headers,
            )
            assert response.status_code == 200
            items = response.json()["items"]
            assert {item["relation_code"] for item in items} == codes
            assert all(item["storage"] == "typed" and item["id"] is None for item in items)

    task_outgoing = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
            "direction": "outgoing",
        },
        headers=headers,
    )
    assert {item["relation_code"] for item in task_outgoing.json()["items"]} == {
        "tasks.task_company",
        "tasks.task_contact",
        "tasks.task_lead",
    }

    task_incoming = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
            "direction": "incoming",
        },
        headers=headers,
    )
    assert {item["relation_code"] for item in task_incoming.json()["items"]} == {
        "tasks.task_deal_context"
    }

    deal_filtered = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
            "relation_code": "crm.deal_company",
        },
        headers=headers,
    )
    assert deal_filtered.status_code == 200
    assert [item["relation_code"] for item in deal_filtered.json()["items"]] == ["crm.deal_company"]

    async with get_session_factory()() as session:
        generic_count = await session.scalar(
            select(func.count())
            .select_from(ProductRelationship)
            .where(ProductRelationship.tenant_id == uuid.UUID(tenant_id))
        )
    assert generic_count == 0


async def test_generic_relationship_preserves_tombstone_when_deal_is_deleted(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Сделка с tombstone")
    task = await _task(client, headers, "Задача с tombstone")

    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {"product_code": "tasks", "entity_type": "task", "entity_id": task["id"]},
            "target": {"product_code": "crm", "entity_type": "deal", "entity_id": deal["id"]},
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201

    deleted = await client.delete(f"/api/v1/deals/{deal['id']}", headers=headers)
    assert deleted.status_code == 204

    listed = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert listed.status_code == 200
    relationship = next(
        item
        for item in listed.json()["items"]
        if item["relation_code"] == "tasks.task_related_to_deal"
    )
    assert relationship["target"]["lifecycle_state"] == "deleted"
    assert relationship["target"]["display_name"] == "Сделка с tombstone"
    assert relationship["target"]["route_key"] == ""

    async with get_session_factory()() as session:
        row = await session.get(ProductRelationship, uuid.UUID(created.json()["id"]))
        event = await session.scalar(
            select(RelationshipLifecycleEvent).where(
                RelationshipLifecycleEvent.tenant_id == uuid.UUID(tenant_id),
                RelationshipLifecycleEvent.relation_code == "tasks.task_related_to_deal",
                RelationshipLifecycleEvent.target_id == uuid.UUID(deal["id"]),
            )
        )
    assert row is not None
    assert row.deleted_at is None
    assert row.target_deleted_at is not None
    assert row.target_snapshot == {
        "schema_version": 1,
        "product_code": "crm",
        "entity_type": "deal",
        "entity_id": deal["id"],
        "display_name": "Сделка с tombstone",
    }
    assert event is not None
    assert event.policy == "preserve_tombstone"
    assert event.snapshot_schema_version == 1
    assert set(event.endpoint_snapshot) == {
        "schema_version",
        "product_code",
        "entity_type",
        "entity_id",
        "display_name",
    }


async def test_relationship_restrict_policy_blocks_endpoint_delete_atomically(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "RESTRICT сделка")
    task = await _task(client, headers, "RESTRICT задача")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {"product_code": "tasks", "entity_type": "task", "entity_id": task["id"]},
            "target": {"product_code": "crm", "entity_type": "deal", "entity_id": deal["id"]},
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201

    original = DEFINITIONS["tasks.task_related_to_deal"]
    monkeypatch.setitem(
        DEFINITIONS,
        "tasks.task_related_to_deal",
        replace(original, target_delete_policy="restrict"),
    )
    response = await client.delete(f"/api/v1/deals/{deal['id']}", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "relationship_lifecycle_restricted"
    assert (await client.get(f"/api/v1/deals/{deal['id']}", headers=headers)).status_code == 200

    async with get_session_factory()() as session:
        row = await session.get(ProductRelationship, uuid.UUID(created.json()["id"]))
        event_count = await session.scalar(
            select(func.count())
            .select_from(RelationshipLifecycleEvent)
            .where(
                RelationshipLifecycleEvent.tenant_id == uuid.UUID(tenant_id),
                RelationshipLifecycleEvent.relation_code == "tasks.task_related_to_deal",
            )
        )
    assert row is not None and row.deleted_at is None and row.target_deleted_at is None
    assert event_count == 0


async def test_typed_relationships_keep_lifecycle_history_when_company_is_deleted(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    company_response = await client.post(
        "/api/v1/companies", json={"name": "Компания lifecycle"}, headers=headers
    )
    contact_response = await client.post(
        "/api/v1/contacts", json={"full_name": "Контакт lifecycle"}, headers=headers
    )
    assert company_response.status_code == contact_response.status_code == 201
    company = company_response.json()
    contact = contact_response.json()

    link = await client.post(
        f"/api/v1/contacts/{contact['id']}/companies",
        json={"company_id": company["id"], "role": "Директор"},
        headers=headers,
    )
    lead = await client.post(
        "/api/v1/leads",
        json={"title": "Лид lifecycle", "company_id": company["id"]},
        headers=headers,
    )
    deal = await _deal(client, headers, "Сделка lifecycle")
    deal_updated = await client.patch(
        f"/api/v1/deals/{deal['id']}",
        json={"company_id": company["id"]},
        headers=headers,
    )
    task = await client.post(
        "/api/v1/tasks",
        json={"title": "Задача lifecycle", "company_id": company["id"]},
        headers=headers,
    )
    assert link.status_code == 201
    assert lead.status_code == 201
    assert deal_updated.status_code == 200
    assert task.status_code == 201

    deleted = await client.delete(f"/api/v1/companies/{company['id']}", headers=headers)
    assert deleted.status_code == 204

    async with get_session_factory()() as session:
        events = list(
            await session.scalars(
                select(RelationshipLifecycleEvent).where(
                    RelationshipLifecycleEvent.tenant_id == uuid.UUID(tenant_id),
                    RelationshipLifecycleEvent.source_id.in_(
                        [
                            uuid.UUID(contact["id"]),
                            uuid.UUID(lead.json()["id"]),
                            uuid.UUID(task.json()["id"]),
                        ]
                    )
                    | (RelationshipLifecycleEvent.target_id == uuid.UUID(company["id"])),
                )
            )
        )
    codes = {event.relation_code for event in events}
    assert {
        "crm.contact_company",
        "crm.lead_company",
        "crm.deal_company",
        "tasks.task_company",
    }.issubset(codes)
    assert all(event.policy == "detach" for event in events)
    assert all(event.endpoint_snapshot["display_name"] == "Компания lifecycle" for event in events)
    assert all(
        set(event.endpoint_snapshot)
        == {"schema_version", "product_code", "entity_type", "entity_id", "display_name"}
        for event in events
    )


async def test_generic_detach_policy_soft_deletes_relationship_history(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "DETACH сделка")
    task = await _task(client, headers, "DETACH задача")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {"product_code": "tasks", "entity_type": "task", "entity_id": task["id"]},
            "target": {"product_code": "crm", "entity_type": "deal", "entity_id": deal["id"]},
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201

    original = DEFINITIONS["tasks.task_related_to_deal"]
    monkeypatch.setitem(
        DEFINITIONS,
        "tasks.task_related_to_deal",
        replace(original, source_delete_policy="detach"),
    )
    deleted = await client.delete(f"/api/v1/tasks/{task['id']}", headers=headers)
    assert deleted.status_code == 204

    async with get_session_factory()() as session:
        row = await session.get(ProductRelationship, uuid.UUID(created.json()["id"]))
        event = await session.scalar(
            select(RelationshipLifecycleEvent).where(
                RelationshipLifecycleEvent.tenant_id == uuid.UUID(tenant_id),
                RelationshipLifecycleEvent.relation_code == "tasks.task_related_to_deal",
            )
        )
    assert row is not None and row.deleted_at is not None
    assert row.source_deleted_at is not None and row.source_snapshot is not None
    assert event is not None and event.policy == "detach"


async def test_concurrent_generic_link_creation_and_endpoint_delete_are_serialized(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Гонка создания и удаления")
    task = await _task(client, headers, "Задача для гонки")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    payload = {
        "relation_code": "tasks.task_related_to_deal",
        "source": {"product_code": "tasks", "entity_type": "task", "entity_id": task["id"]},
        "target": {"product_code": "crm", "entity_type": "deal", "entity_id": deal["id"]},
        "metadata": {},
    }

    created, deleted = await asyncio.gather(
        client.post("/api/v1/relationships", json=payload, headers=headers),
        client.delete(f"/api/v1/deals/{deal['id']}", headers=headers),
    )
    assert deleted.status_code == 204
    assert created.status_code in {201, 404}

    async with get_session_factory()() as session:
        active_rows = await session.scalar(
            select(func.count())
            .select_from(ProductRelationship)
            .where(
                ProductRelationship.tenant_id == uuid.UUID(tenant_id),
                ProductRelationship.target_id == uuid.UUID(deal["id"]),
                ProductRelationship.deleted_at.is_(None),
                ProductRelationship.target_deleted_at.is_(None),
            )
        )
    assert active_rows == 0

    if created.status_code == 201:
        listed = await client.get(
            "/api/v1/relationships",
            params={
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            headers=headers,
        )
        tombstone = next(
            item
            for item in listed.json()["items"]
            if item["relation_code"] == "tasks.task_related_to_deal"
        )
        assert tombstone["target"]["lifecycle_state"] == "deleted"


async def test_typed_lifecycle_history_api_returns_tombstone_and_is_tenant_scoped(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    company = await client.post(
        "/api/v1/companies", json={"name": "Компания в истории"}, headers=headers
    )
    contact = await client.post(
        "/api/v1/contacts", json={"full_name": "Контакт в истории"}, headers=headers
    )
    assert company.status_code == contact.status_code == 201
    link = await client.post(
        f"/api/v1/contacts/{contact.json()['id']}/companies",
        json={"company_id": company.json()["id"], "role": "Партнёр"},
        headers=headers,
    )
    assert link.status_code == 201
    deleted = await client.delete(f"/api/v1/companies/{company.json()['id']}", headers=headers)
    assert deleted.status_code == 204

    history = await client.get(
        "/api/v1/relationship-lifecycle-history",
        params={
            "product_code": "crm",
            "entity_type": "contact",
            "entity_id": contact.json()["id"],
        },
        headers=headers,
    )
    assert history.status_code == 200
    assert history.json()["total"] == 1
    event = history.json()["items"][0]
    assert event["relation_code"] == "crm.contact_company"
    assert event["storage"] == "typed"
    assert event["endpoint_side"] == "target"
    assert event["policy"] == "detach"
    assert event["source"]["lifecycle_state"] == "active"
    assert event["target"]["lifecycle_state"] == "deleted"
    assert event["target"]["display_name"] == "Компания в истории"
    assert event["target"]["route_key"] == ""
    assert event["relationship_id"] is None
    assert event["can_restore"] is False

    registration = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "email": "lifecycle-history-other@example.com",
            "organization_slug": "lifecycle-history-other",
        },
    )
    assert registration.status_code == 201
    other_token = registration.json()["access_token"]
    other_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    other_tenant_id = other_me.json()["memberships"][0]["tenant_id"]
    other_headers = _headers(other_token, other_tenant_id)
    denied = await client.get(
        "/api/v1/relationship-lifecycle-history",
        params={
            "product_code": "crm",
            "entity_type": "contact",
            "entity_id": contact.json()["id"],
        },
        headers=other_headers,
    )
    assert denied.status_code == 404


async def test_generic_lifecycle_history_exposes_safe_restore_availability(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Сделка для истории generic")
    task = await _task(client, headers, "Задача для истории generic")
    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201
    deleted = await client.delete(f"/api/v1/deals/{deal['id']}", headers=headers)
    assert deleted.status_code == 204

    async with get_session_factory()() as session:
        event = await session.scalar(
            select(RelationshipLifecycleEvent).where(
                RelationshipLifecycleEvent.tenant_id == uuid.UUID(tenant_id),
                RelationshipLifecycleEvent.relation_code == "tasks.task_related_to_deal",
            )
        )
    assert event is not None
    assert event.relationship_id == uuid.UUID(created.json()["id"])

    history = await client.get(
        "/api/v1/relationship-lifecycle-history",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    assert history.status_code == 200
    item = history.json()["items"][0]
    assert item["storage"] == "generic"
    assert item["target"]["lifecycle_state"] == "deleted"
    assert item["relationship_id"] == created.json()["id"]
    assert item["can_restore"] is False

    restore = await client.post(
        f"/api/v1/relationships/{created.json()['id']}/restore",
        headers=headers,
    )
    assert restore.status_code == 409
    assert restore.json()["error"]["code"] == "relationship_endpoint_not_restored"


async def test_generic_detached_relationship_restores_after_provider_recovers_endpoint(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    deal = await _deal(client, headers, "Сделка для восстановления связи")
    task = await _task(client, headers, "Задача для восстановления связи")
    await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {
                "product_code": "tasks",
                "entity_type": "task",
                "entity_id": task["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201

    original = DEFINITIONS["tasks.task_related_to_deal"]
    monkeypatch.setitem(
        DEFINITIONS,
        "tasks.task_related_to_deal",
        replace(original, source_delete_policy="detach"),
    )
    deleted = await client.delete(f"/api/v1/tasks/{task['id']}", headers=headers)
    assert deleted.status_code == 204

    task_provider = PROVIDERS[("tasks", "task")]

    async def recovered_lock(_session, _tenant_id, _reference) -> None:
        return None

    async def recovered_preview(_session, _tenant_id, reference):
        return EntityPreview(
            product_code=reference.product_code,
            entity_type=reference.entity_type,
            entity_id=reference.entity_id,
            display_name="Восстановленная задача",
            route_key="tasks.task.detail",
            lifecycle_state="active",
        )

    monkeypatch.setattr(task_provider, "lock", recovered_lock)
    monkeypatch.setattr(task_provider, "get_preview", recovered_preview)

    history = await client.get(
        "/api/v1/relationship-lifecycle-history",
        params={
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
        },
        headers=headers,
    )
    assert history.status_code == 200
    assert history.json()["items"][0]["can_restore"] is True

    restored = await client.post(
        f"/api/v1/relationships/{created.json()['id']}/restore",
        headers=headers,
    )
    assert restored.status_code == 200
    assert restored.json()["source"]["lifecycle_state"] == "active"

    async with get_session_factory()() as session:
        row = await session.get(ProductRelationship, uuid.UUID(created.json()["id"]))
    assert row is not None
    assert row.deleted_at is None
    assert row.source_deleted_at is None
    assert row.source_snapshot is None
