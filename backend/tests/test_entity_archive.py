"""Archive/restore lifecycle for the five cross-product relationship endpoints."""

import pytest
from httpx import AsyncClient

from tests.test_relationships import _deal, _headers, _owner, _task


@pytest.mark.parametrize(
    ("path", "payload", "patch"),
    [
        ("companies", {"name": "Архивная компания"}, {"name": "Изменение"}),
        ("contacts", {"full_name": "Архивный контакт"}, {"position": "Изменение"}),
        ("leads", {"title": "Архивный лид"}, {"title": "Изменение"}),
        ("deals", None, {"title": "Изменение"}),
        ("tasks", {"title": "Архивная задача"}, {"title": "Изменение"}),
    ],
)
async def test_archive_restore_contract_for_all_relationship_endpoints(
    client: AsyncClient, path: str, payload: dict | None, patch: dict
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    if path == "deals":
        created = await _deal(client, headers, "Архивная сделка")
    else:
        response = await client.post(f"/api/v1/{path}", json=payload, headers=headers)
        assert response.status_code == 201
        created = response.json()
    entity_id = created["id"]

    archived = await client.post(f"/api/v1/{path}/{entity_id}/archive", headers=headers)
    assert archived.status_code == 200
    assert archived.json()["archived_at"] is not None
    assert archived.json()["archived_by"] is not None

    # Повторный вызов идемпотентен и не меняет отметку времени.
    archived_again = await client.post(f"/api/v1/{path}/{entity_id}/archive", headers=headers)
    assert archived_again.status_code == 200
    assert archived_again.json()["archived_at"] == archived.json()["archived_at"]

    default_list = await client.get(f"/api/v1/{path}", headers=headers)
    assert default_list.status_code == 200
    assert all(item["id"] != entity_id for item in default_list.json()["items"])

    archive_list = await client.get(
        f"/api/v1/{path}", params={"include_archived": True}, headers=headers
    )
    assert archive_list.status_code == 200
    assert any(item["id"] == entity_id for item in archive_list.json()["items"])

    blocked_update = await client.patch(f"/api/v1/{path}/{entity_id}", json=patch, headers=headers)
    assert blocked_update.status_code == 409
    assert blocked_update.json()["error"]["code"] == "entity_archived"

    restored = await client.post(f"/api/v1/{path}/{entity_id}/restore", headers=headers)
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None
    assert restored.json()["archived_by"] is None

    restored_again = await client.post(f"/api/v1/{path}/{entity_id}/restore", headers=headers)
    assert restored_again.status_code == 200
    assert restored_again.json()["archived_at"] is None

    active_list = await client.get(f"/api/v1/{path}", headers=headers)
    assert any(item["id"] == entity_id for item in active_list.json()["items"])


async def test_archive_preserves_typed_and_generic_relationships(client: AsyncClient) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    company = await client.post(
        "/api/v1/companies", json={"name": "Компания со связями"}, headers=headers
    )
    contact = await client.post(
        "/api/v1/contacts", json={"full_name": "Контакт со связями"}, headers=headers
    )
    company_id = company.json()["id"]
    contact_id = contact.json()["id"]

    link = await client.post(
        f"/api/v1/contacts/{contact_id}/companies",
        json={"company_id": company_id, "role": "director"},
        headers=headers,
    )
    assert link.status_code == 201

    archived_company = await client.post(f"/api/v1/companies/{company_id}/archive", headers=headers)
    assert archived_company.status_code == 200

    typed = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "crm",
            "entity_type": "company",
            "entity_id": company_id,
        },
        headers=headers,
    )
    assert typed.status_code == 200
    company_link = next(
        item for item in typed.json()["items"] if item["relation_code"] == "crm.contact_company"
    )
    assert company_link["target"]["lifecycle_state"] == "archived"

    blocked_fk = await client.post(
        "/api/v1/leads",
        json={"title": "Новая заявка", "company_id": company_id},
        headers=headers,
    )
    assert blocked_fk.status_code == 409
    assert blocked_fk.json()["error"]["code"] == "entity_archived"

    restored_company = await client.post(f"/api/v1/companies/{company_id}/restore", headers=headers)
    assert restored_company.status_code == 200
    typed_after_restore = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "crm",
            "entity_type": "company",
            "entity_id": company_id,
        },
        headers=headers,
    )
    restored_link = next(
        item
        for item in typed_after_restore.json()["items"]
        if item["relation_code"] == "crm.contact_company"
    )
    assert restored_link["target"]["lifecycle_state"] == "active"

    archived_contact = await client.post(f"/api/v1/contacts/{contact_id}/archive", headers=headers)
    assert archived_contact.status_code == 200
    blocked_contact_fk = await client.post(
        "/api/v1/leads",
        json={"title": "Лид с архивным контактом", "contact_id": contact_id},
        headers=headers,
    )
    assert blocked_contact_fk.status_code == 409
    restored_contact = await client.post(f"/api/v1/contacts/{contact_id}/restore", headers=headers)
    assert restored_contact.status_code == 200

    lead = await client.post("/api/v1/leads", json={"title": "Лид для проверки"}, headers=headers)
    pipeline = await client.get("/api/v1/pipelines", headers=headers)
    stage_id = pipeline.json()["items"][0]["stages"][0]["id"]
    archived_lead = await client.post(f"/api/v1/leads/{lead.json()['id']}/archive", headers=headers)
    assert archived_lead.status_code == 200
    blocked_lead_fk = await client.post(
        "/api/v1/deals",
        json={
            "title": "Сделка с архивным лидом",
            "stage_id": stage_id,
            "lead_id": lead.json()["id"],
        },
        headers=headers,
    )
    assert blocked_lead_fk.status_code == 409
    restored_lead = await client.post(f"/api/v1/leads/{lead.json()['id']}/restore", headers=headers)
    assert restored_lead.status_code == 200

    deal = await _deal(client, headers, "Сделка с generic relation")
    task = await _task(client, headers, "Задача с generic relation")
    enabled = await client.put(
        "/api/v1/relationship-policies/tasks.task_related_to_deal",
        json={"is_enabled": True},
        headers=headers,
    )
    assert enabled.status_code == 200
    relation = await client.post(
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
    assert relation.status_code == 201

    archived_deal = await client.post(f"/api/v1/deals/{deal['id']}/archive", headers=headers)
    assert archived_deal.status_code == 200
    task_relations = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    preserved = next(
        item
        for item in task_relations.json()["items"]
        if item["relation_code"] == "tasks.task_related_to_deal"
    )
    assert preserved["id"] == relation.json()["id"]
    assert preserved["target"]["lifecycle_state"] == "archived"
    blocked_task_fk = await client.post(
        "/api/v1/tasks",
        json={"title": "Задача с архивной сделкой", "deal_id": deal["id"]},
        headers=headers,
    )
    assert blocked_task_fk.status_code == 409

    blocked_generic = await client.post(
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
    assert blocked_generic.status_code == 409
    assert blocked_generic.json()["error"]["code"] == "relationship_endpoint_archived"

    restored_deal = await client.post(f"/api/v1/deals/{deal['id']}/restore", headers=headers)
    assert restored_deal.status_code == 200
    task_relations_after = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "tasks",
            "entity_type": "task",
            "entity_id": task["id"],
        },
        headers=headers,
    )
    restored_relation = next(
        item
        for item in task_relations_after.json()["items"]
        if item["relation_code"] == "tasks.task_related_to_deal"
    )
    assert restored_relation["id"] == relation.json()["id"]
    assert restored_relation["target"]["lifecycle_state"] == "active"

    archived_task = await client.post(f"/api/v1/tasks/{task['id']}/archive", headers=headers)
    assert archived_task.status_code == 200
    blocked_archived_task_relation = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": "tasks.task_related_to_deal",
            "source": {"product_code": "tasks", "entity_type": "task", "entity_id": task["id"]},
            "target": {"product_code": "crm", "entity_type": "deal", "entity_id": deal["id"]},
            "metadata": {},
        },
        headers=headers,
    )
    assert blocked_archived_task_relation.status_code == 409
    restored_task = await client.post(f"/api/v1/tasks/{task['id']}/restore", headers=headers)
    assert restored_task.status_code == 200
