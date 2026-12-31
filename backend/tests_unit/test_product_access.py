"""Доступ участника к продукту: состояние и эффективные права."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.v1.deps import get_core_verified_tenant_context, get_tenant_db_session
from app.api.v1.endpoints.product_registry import router
from app.core.tenant import TenantContext
from app.modules.product_registry import service
from app.platform_core.product_registry.manifests import WAREHOUSE_MANIFEST


@pytest.fixture(autouse=True)
def manifest(monkeypatch):
    monkeypatch.setattr(
        service,
        "get_product_manifest",
        lambda code: WAREHOUSE_MANIFEST if code == "warehouse" else None,
    )


@pytest.mark.parametrize("role", ["owner", "admin", "member"])
async def test_active_product_uses_server_permissions(monkeypatch, role):
    check = AsyncMock()
    monkeypatch.setattr(service, "ensure_product_active", check)
    context = TenantContext(uuid4(), uuid4(), role)
    result = await service.get_product_access(None, context, "warehouse")
    assert result.available
    assert "warehouse.view" in result.permissions
    assert "warehouse.document.manage" in result.permissions
    assert ("warehouse.document.post" in result.permissions) == (role != "member")
    assert set(result.permissions) <= set(WAREHOUSE_MANIFEST.permissions)
    assert "product.manage" not in result.permissions
    check.assert_awaited_once_with(None, context.tenant_id, "warehouse")


@pytest.mark.parametrize("status", [403, 409])
async def test_inactive_entitlement_installation_or_dependency_denies_access(monkeypatch, status):
    monkeypatch.setattr(
        service, "ensure_product_active", AsyncMock(side_effect=HTTPException(status))
    )
    result = await service.get_product_access(
        None, TenantContext(uuid4(), uuid4(), "owner"), "warehouse"
    )
    assert not result.available
    assert result.permissions == []


async def test_unknown_role_does_not_inherit_member_rights(monkeypatch):
    monkeypatch.setattr(service, "ensure_product_active", AsyncMock())
    result = await service.get_product_access(
        None, TenantContext(uuid4(), uuid4(), "unknown"), "warehouse"
    )
    assert result.permissions == []


async def test_unexpected_error_is_not_reported_as_product_state(monkeypatch):
    monkeypatch.setattr(service, "ensure_product_active", AsyncMock(side_effect=HTTPException(503)))
    with pytest.raises(HTTPException) as error:
        await service.get_product_access(
            None, TenantContext(uuid4(), uuid4(), "owner"), "warehouse"
        )
    assert error.value.status_code == 503


async def test_unknown_product_is_not_available():
    with pytest.raises(HTTPException) as error:
        await service.get_product_access(None, TenantContext(uuid4(), uuid4(), "owner"), "missing")
    assert error.value.status_code == 404


async def test_member_can_check_access_without_product_administration(monkeypatch):
    app = FastAPI()
    app.include_router(router)
    context = TenantContext(uuid4(), uuid4(), "member")
    app.dependency_overrides[get_core_verified_tenant_context] = lambda: context
    app.dependency_overrides[get_tenant_db_session] = lambda: None
    check = AsyncMock()
    monkeypatch.setattr(service, "ensure_product_active", check)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/organizations/current/products/warehouse/access")
    assert response.status_code == 200
    assert response.json()["available"]
    assert "warehouse.view" in response.json()["permissions"]
    check.assert_awaited_once_with(None, context.tenant_id, "warehouse")


async def test_anonymous_access_check_does_not_open_tenant_database():
    app = FastAPI()
    app.include_router(router)
    opened = False

    async def session():
        nonlocal opened
        opened = True
        yield None

    app.dependency_overrides[get_tenant_db_session] = session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/organizations/current/products/warehouse/access")
    assert response.status_code == 401
    assert not opened
