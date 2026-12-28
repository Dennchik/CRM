from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.core.database import get_session_factory
from app.modules.product_registry.models import TenantProductEntitlement
from tests.test_auth import REGISTER_PAYLOAD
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

    products = await client.get("/api/v1/organizations/current/products", headers=headers)
    warehouse = next(item for item in products.json() if item["product_code"] == "warehouse")
    assert warehouse["manifest_current"] is True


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

    payload = {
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
    }
    denied = await client.post("/api/v1/relationships", json=payload, headers=headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "relationship_policy_denied"

    await _enable_policy(client, headers, code)
    created = await client.post("/api/v1/relationships", json=payload, headers=headers)
    assert created.status_code == 201
    relationship_id = created.json()["id"]
    assert created.json()["storage"] == "generic"

    outgoing = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "warehouse",
            "entity_type": source_type,
            "entity_id": source["id"],
            "direction": "outgoing",
        },
        headers=headers,
    )
    assert outgoing.status_code == 200
    assert any(item["id"] == relationship_id for item in outgoing.json()["items"])

    incoming = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "crm",
            "entity_type": target_type,
            "entity_id": target["id"],
            "direction": "incoming",
        },
        headers=headers,
    )
    assert incoming.status_code == 200
    assert any(item["id"] == relationship_id for item in incoming.json()["items"])


async def test_warehouse_product_is_registered_but_not_enabled_by_default(
    client: AsyncClient,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)

    catalog = await client.get("/api/v1/catalog/products", headers=headers)
    assert catalog.status_code == 200
    warehouse = next(item for item in catalog.json() if item["product_code"] == "warehouse")
    assert warehouse["available"] is True

    products = await client.get("/api/v1/organizations/current/products", headers=headers)
    warehouse_state = next(item for item in products.json() if item["product_code"] == "warehouse")
    assert warehouse_state["entitlement_status"] == "not_granted"
    assert warehouse_state["installation_status"] is None
    assert warehouse_state["manifest_current"] is True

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

    active_relationship = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "warehouse",
            "entity_type": "warehouse",
            "entity_id": warehouse["id"],
            "direction": "outgoing",
        },
        headers=headers,
    )
    assert active_relationship.status_code == 200
    assert active_relationship.json()["items"][0]["source"]["lifecycle_state"] == "active"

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
            "direction": "incoming",
        },
        headers=headers,
    )
    assert history.status_code == 200
    relationship = history.json()["items"][0]
    assert relationship["source"]["lifecycle_state"] == "deleted"
    assert relationship["source"]["display_name"] == "Основной склад"
    assert relationship["source"]["route_key"] == ""


async def test_warehouse_relationship_permissions_cover_both_endpoints(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token, tenant_id = await _owner(client)
    headers = _headers(token, tenant_id)
    await _activate_warehouse(client, headers, tenant_id)
    warehouse = await _warehouse(client, headers, "WH-PERM")
    company_response = await client.post(
        "/api/v1/companies", json={"name": "Компания для прав WMS"}, headers=headers
    )
    assert company_response.status_code == 201
    company = company_response.json()
    code = "warehouse.warehouse_company"
    await _enable_policy(client, headers, code)

    payload = {
        "relation_code": code,
        "source": {
            "product_code": "warehouse",
            "entity_type": "warehouse",
            "entity_id": warehouse["id"],
        },
        "target": {
            "product_code": "crm",
            "entity_type": "company",
            "entity_id": company["id"],
        },
    }

    from app.modules.relationships.providers import get_provider
    from app.modules.relationships.schemas import EntityReference

    endpoints = (
        (
            EntityReference(
                product_code="warehouse",
                entity_type="warehouse",
                entity_id=UUID(warehouse["id"]),
            ),
            {
                "product_code": "warehouse",
                "entity_type": "warehouse",
                "entity_id": warehouse["id"],
            },
        ),
        (
            EntityReference(
                product_code="crm",
                entity_type="company",
                entity_id=UUID(company["id"]),
            ),
            {
                "product_code": "crm",
                "entity_type": "company",
                "entity_id": company["id"],
            },
        ),
    )

    for reference, _params in endpoints:
        provider = get_provider(reference)
        assert provider is not None
        monkeypatch.setattr(provider, "can_manage", lambda _role_code: False)
        denied = await client.post("/api/v1/relationships", json=payload, headers=headers)
        assert denied.status_code == 404
        assert denied.json()["error"]["code"] == "relationship_endpoint_forbidden"
        monkeypatch.undo()

    created = await client.post("/api/v1/relationships", json=payload, headers=headers)
    assert created.status_code == 201

    for reference, params in endpoints:
        provider = get_provider(reference)
        assert provider is not None
        monkeypatch.setattr(provider, "can_view", lambda _role_code: False)
        hidden = await client.get("/api/v1/relationships", params=params, headers=headers)
        assert hidden.status_code == 200
        assert hidden.json()["total"] == 0
        monkeypatch.undo()


async def test_warehouse_relationships_are_isolated_between_tenants(client: AsyncClient) -> None:
    token_a, tenant_a = await _owner(client)
    headers_a = _headers(token_a, tenant_a)
    await _activate_warehouse(client, headers_a, tenant_a)
    warehouse_a = await _warehouse(client, headers_a, "WH-A")
    company_a_response = await client.post(
        "/api/v1/companies", json={"name": "Компания A"}, headers=headers_a
    )
    assert company_a_response.status_code == 201
    company_a = company_a_response.json()
    code = "warehouse.warehouse_company"
    await _enable_policy(client, headers_a, code)

    own_a = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": code,
            "source": {
                "product_code": "warehouse",
                "entity_type": "warehouse",
                "entity_id": warehouse_a["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "company",
                "entity_id": company_a["id"],
            },
        },
        headers=headers_a,
    )
    assert own_a.status_code == 201

    suffix = uuid4().hex[:8]
    registration = await client.post(
        "/api/v1/auth/register",
        json={
            **REGISTER_PAYLOAD,
            "organization_slug": f"warehouse-other-{suffix}",
            "email": f"warehouse-other-{suffix}@example.com",
        },
    )
    assert registration.status_code == 201
    token_b = registration.json()["access_token"]
    me_b = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_b}"})
    tenant_b = me_b.json()["memberships"][0]["tenant_id"]
    headers_b = _headers(token_b, tenant_b)
    await _activate_warehouse(client, headers_b, tenant_b)
    warehouse_b = await _warehouse(client, headers_b, "WH-B")
    company_b_response = await client.post(
        "/api/v1/companies", json={"name": "Компания B"}, headers=headers_b
    )
    assert company_b_response.status_code == 201
    company_b = company_b_response.json()
    await _enable_policy(client, headers_b, code)

    foreign_read = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "warehouse",
            "entity_type": "warehouse",
            "entity_id": warehouse_a["id"],
        },
        headers=headers_b,
    )
    assert foreign_read.status_code == 404
    assert foreign_read.json()["error"]["code"] == "relationship_endpoint_not_found"

    foreign_source = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": code,
            "source": {
                "product_code": "warehouse",
                "entity_type": "warehouse",
                "entity_id": warehouse_a["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "company",
                "entity_id": company_b["id"],
            },
        },
        headers=headers_b,
    )
    assert foreign_source.status_code == 404
    assert foreign_source.json()["error"]["code"] == "relationship_endpoint_not_found"

    foreign_target = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": code,
            "source": {
                "product_code": "warehouse",
                "entity_type": "warehouse",
                "entity_id": warehouse_b["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "company",
                "entity_id": company_a["id"],
            },
        },
        headers=headers_b,
    )
    assert foreign_target.status_code == 404
    assert foreign_target.json()["error"]["code"] == "relationship_endpoint_not_found"

    own_b = await client.post(
        "/api/v1/relationships",
        json={
            "relation_code": code,
            "source": {
                "product_code": "warehouse",
                "entity_type": "warehouse",
                "entity_id": warehouse_b["id"],
            },
            "target": {
                "product_code": "crm",
                "entity_type": "company",
                "entity_id": company_b["id"],
            },
        },
        headers=headers_b,
    )
    assert own_b.status_code == 201
    own_read = await client.get(
        "/api/v1/relationships",
        params={
            "product_code": "warehouse",
            "entity_type": "warehouse",
            "entity_id": warehouse_b["id"],
            "direction": "outgoing",
        },
        headers=headers_b,
    )
    assert own_read.status_code == 200
    assert [item["id"] for item in own_read.json()["items"]] == [own_b.json()["id"]]
