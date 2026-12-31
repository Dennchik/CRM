"""Навигация участника и совместимость исправленного описания меню."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.v1.deps import get_core_verified_tenant_context, get_tenant_db_session
from app.api.v1.endpoints.product_registry import router
from app.core.tenant import TenantContext
from app.modules.product_registry import service
from app.modules.product_registry.models import TenantProductEntitlement, TenantProductInstallation
from app.platform_core.product_registry import registry
from app.platform_core.product_registry.contracts import ProductNavigationItem
from app.platform_core.product_registry.manifests import (
    CRM_MANIFEST,
    TASKS_MANIFEST,
    WAREHOUSE_MANIFEST,
)
from app.platform_core.product_registry.navigation_compatibility import (
    installation_manifest_matches,
)

MANIFESTS = [CRM_MANIFEST, TASKS_MANIFEST, WAREHOUSE_MANIFEST]


@pytest.fixture
def manifests(monkeypatch):
    monkeypatch.setattr(service, "list_product_manifests", lambda: MANIFESTS)
    monkeypatch.setattr(
        service,
        "get_product_manifest",
        lambda code: next((item for item in MANIFESTS if item.product_code == code), None),
    )


@pytest.mark.parametrize("role", ["owner", "admin", "member", "unknown"])
async def test_navigation_uses_effective_permissions(manifests, monkeypatch, role):
    monkeypatch.setattr(service, "ensure_product_active", AsyncMock())
    context = TenantContext(uuid4(), uuid4(), role)
    rows = await service.list_participant_products(None, context)
    assert len(rows) == 3
    for row in rows:
        assert all(item.permission in row.permissions for item in row.navigation)
        assert "blockers" not in row.model_dump()
        assert "product.manage" not in row.permissions
    if role == "unknown":
        assert all(row.navigation == [] for row in rows)


@pytest.mark.parametrize("disabled", ["crm", "tasks", "warehouse"])
async def test_inactive_product_has_no_navigation(manifests, monkeypatch, disabled):
    async def ensure(session, tenant, code):
        if code == disabled:
            raise HTTPException(409)

    monkeypatch.setattr(service, "ensure_product_active", ensure)
    rows = await service.list_participant_products(None, TenantContext(uuid4(), uuid4(), "owner"))
    row = next(item for item in rows if item.product_code == disabled)
    assert not row.available and row.navigation == [] and row.permissions == []


async def test_member_endpoint_does_not_require_product_administration(manifests, monkeypatch):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_core_verified_tenant_context] = lambda: TenantContext(
        uuid4(), uuid4(), "member"
    )
    app.dependency_overrides[get_tenant_db_session] = lambda: None
    monkeypatch.setattr(service, "ensure_product_active", AsyncMock())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/organizations/current/product-access")
    assert response.status_code == 200 and len(response.json()) == 3


def previous_manifest(manifest):
    if manifest.product_code == "crm":
        keys = {"crm.companies", "crm.contacts", "crm.leads", "crm.deals"}
        navigation = tuple(item for item in manifest.navigation if item.item_code in keys)
    elif manifest.product_code == "tasks":
        navigation = (
            ProductNavigationItem("tasks.tasks", "Задачи", "/tasks", "task.view"),
            ProductNavigationItem(
                "tasks.templates", "Шаблоны задач", "/task-templates", "task.view"
            ),
        )
    else:
        navigation = tuple(
            item
            for item in manifest.navigation
            if item.item_code
            in {
                "warehouse.warehouses",
                "warehouse.products",
            }
        )
    return replace(manifest, navigation=navigation)


@pytest.mark.parametrize("manifest", MANIFESTS)
def test_known_previous_navigation_is_compatible(manifest):
    assert installation_manifest_matches(
        manifest, registry.manifest_digest(previous_manifest(manifest))
    )
    assert installation_manifest_matches(manifest, registry.manifest_digest(manifest))
    assert not installation_manifest_matches(manifest, "outdated")


@pytest.mark.parametrize("manifest", MANIFESTS)
@pytest.mark.parametrize(
    "field,value",
    [
        ("version", "9.0.0"),
        ("permissions", ("changed.view",)),
        ("dependencies", ()),
        ("data_ownership", ("other_table",)),
        ("relationship_definitions", ()),
        ("modules", ()),
    ],
)
def test_compatibility_does_not_accept_changed_business_contract(manifest, field, value):
    installed = registry.manifest_digest(previous_manifest(manifest))
    changed = replace(manifest, **{field: value})
    assert not installation_manifest_matches(changed, installed)


@pytest.mark.parametrize(
    "item",
    [
        ProductNavigationItem("other.menu", "Чужой ключ", "/companies", "company.view"),
        ProductNavigationItem("crm.invalid", "Чужое право", "/companies", "warehouse.view"),
        ProductNavigationItem("crm.invalid", "Внешний адрес", "//example.com", "company.view"),
    ],
)
def test_registry_rejects_invalid_navigation(monkeypatch, item):
    monkeypatch.setattr(registry, "_manifests", {})
    with pytest.raises(ValueError):
        registry.register_product(replace(CRM_MANIFEST, navigation=(item,)))


@pytest.mark.parametrize("disabled", ["crm", "tasks", "warehouse"])
@pytest.mark.parametrize("state", ["installed", "disabled", "suspended"])
async def test_real_state_and_dependency_rules_filter_all_products(manifests, disabled, state):
    installations = [
        TenantProductInstallation(
            tenant_id=uuid4(),
            product_code=manifest.product_code,
            status=state if manifest.product_code == disabled else "active",
            manifest_version=manifest.version,
            manifest_digest=registry.manifest_digest(manifest),
        )
        for manifest in MANIFESTS
    ]
    session = SimpleNamespace(
        scalars=AsyncMock(return_value=installations),
        scalar=AsyncMock(return_value=TenantProductEntitlement(status="granted")),
    )
    rows = await service.list_participant_products(
        session, TenantContext(uuid4(), uuid4(), "owner")
    )
    for row in rows:
        denied = row.product_code == disabled or (disabled == "crm" and row.product_code == "tasks")
        assert row.available is not denied
        assert bool(row.navigation) is not denied


async def test_anonymous_bulk_access_does_not_open_database():
    app = FastAPI()
    app.include_router(router)
    opened = False

    async def session():
        nonlocal opened
        opened = True
        yield None

    app.dependency_overrides[get_tenant_db_session] = session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/organizations/current/product-access")
    assert response.status_code == 401 and not opened
