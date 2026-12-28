from datetime import UTC, datetime
from uuid import UUID

import pytest
from httpx import AsyncClient

from app.core.database import get_session_factory
from app.modules.product_registry.models import TenantProductEntitlement
from tests.test_deals import _headers, _owner
from tests.test_relationships import _deal


async def _activate_warehouse(client: AsyncClient, headers: dict[str, str], tenant_id: str) -> None:
    async with get_session_factory()() as session:
        session.add(
            TenantProductEntitlement(
                tenant_id=UUID(tenant_id),
                product_code="warehouse",
                status="granted",
                source="test",
                granted_at=datetime.now(UTC),
            )
        )
        await session.commit()

    installed = await client.post(
        "/api/v1/organizations/current/products/warehouse/install", headers=headers
    )
    assert installed.status_code == 200
    activated = await client.post(
        "/api/v1/organizations/current/products/warehouse/activate", headers=headers
    )
    assert activated.status_code == 200


async def _warehouse(client: AsyncClient, headers: dict[str, str], code: str = "WH-01") -> dict:
    response = await client.post(
        "/api/v1/warehouse/warehouses",
        json={"code": code, "name": "Основной склад", "address": "Москва"},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


async def _product(client: AsyncClient, headers: dict[str, str], sku: str = "SKU-01") -> dict:
    response = await client.post(
        "/api/v1/warehouse/products",
        json={"sku": sku, "name": "Тестовый товар", "unit": "шт."},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()


async def _enable_policy(client: AsyncClient, headers: dict[str, str], code: str) -> None:
    response = await client.put(
        f"/api/v1/relationship-policies/{code}",
        json={"is_enabled": True},
        headers=headers,
    )
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("code", "source_type", "target_type"),
    [
        ("warehouse.warehouse_company", "warehouse", "company"),
        ("warehouse.warehouse_deal", "warehouse", "deal"),
        ("warehouse.warehouse_contact", "warehouse", "contact"),
        ("warehouse.product_deal", "product", "deal"),
    ],
)
async def test_warehouse_relationships_use_persistent_entities(
    client: AsyncClient, code: str, source_type: str, target_type: str
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    await _activate_warehouse(client, headers, tenant_id)

    source = (
        await _warehouse(client, headers)
        if source_type == "warehouse"
        else await _product(client, headers)
    )
    if target_type == "company":
        response = await client.post(
            "/api/v1/companies", json={"name": "Компания WMS"}, headers=headers
        )
        assert response.status_code == 201
        target = response.json()
    elif target_type == "contact":
        response = await client.post(
            "/api/v1/contacts", json={"full_name": "Контакт WMS"}, headers=headers
        )
        assert response.status_code == 201
        target = response.json()
    else:
        target = await _deal(client, headers, "Сделка WMS")

    await _enable_policy(client, headers, code)
    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": code,
            "source": {
                "product_code": "warehouse",
                "entity_type": source_type,
                "entity_id": source["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": target_type,
                "entity_id": target["id"],
            },
            "metadata": {},
        },
        headers=headers,
    )
    assert created.status_code == 201
    assert created.json()["storage"] == "generic"

    listed = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "warehouse",
            "entity_type": source_type,
            "entity_id": source["id"],
        },
        headers=headers,
    )
    assert listed.status_code == 200
    assert any(item["id"] == created.json()["id"] for item in listed.json()["items"])


async def test_warehouse_product_is_registered_but_not_enabled_by_default(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    catalog = await client.get("/api/v1/catalog/products", headers=headers)
    assert catalog.status_code == 200
    warehouse = next(item for item in catalog.json() if item["product_code"] == "warehouse")
    assert warehouse["available"] is True

    denied = await client.get("/api/v1/warehouse/warehouses", headers=headers)
    assert denied.status_code == 409


async def test_warehouse_archive_restore_and_relationship_tombstone(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    await _activate_warehouse(client, headers, tenant_id)
    warehouse = await _warehouse(client, headers)
    deal = await _deal(client, headers, "Сделка архива WMS")
    code = "warehouse.warehouse_deal"
    await _enable_policy(client, headers, code)

    created = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": code,
            "source": {
                "product_code": "warehouse",
                "entity_type": "warehouse",
                "entity_id": warehouse["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
        },
        headers=headers,
    )
    assert created.status_code == 201

    archived = await client.post(
        f"/api/v1/warehouse/warehouses/{warehouse['id']}/archive", headers=headers
    )
    assert archived.status_code == 200
    blocked = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": code,
            "source": {
                "product_code": "warehouse",
                "entity_type": "warehouse",
                "entity_id": warehouse["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "deal",
                "entity_id": deal["id"],
            },
        },
        headers=headers,
    )
    assert blocked.status_code == 409

    restored = await client.post(
        f"/api/v1/warehouse/warehouses/{warehouse['id']}/restore", headers=headers
    )
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None

    deleted = await client.delete(
        f"/api/v1/warehouse/warehouses/{warehouse['id']}", headers=headers
    )
    assert deleted.status_code == 204

    history = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "crm",
            "entity_type": "deal",
            "entity_id": deal["id"],
        },
        headers=headers,
    )
    assert history.status_code == 200
    assert history.json()["items"][0]["source"]["lifecycle_state"] == "deleted"
