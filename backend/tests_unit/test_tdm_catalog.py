"""Читаемые операторские справочники без подключения к базам данных."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import tdm_admin
from app.platform_core.database_registry.catalog import list_tenant_databases
from app.platform_core.database_registry.models import TenantDatabaseOperation
from app.platform_core.identity.models import User


def catalog_row():
    return dict(
        tenant_id=uuid4(),
        organization_name="Проверочная организация",
        organization_slug="check",
        organization_active=True,
        placement_id=None,
        placement_status=None,
        database_name=None,
        cluster_id=None,
        cluster_code=None,
        cluster_active=None,
        updated_at=None,
    )


def mapped_result(rows):
    result = Mock()
    result.mappings.return_value.all.return_value = rows
    result.mappings.return_value.__iter__ = Mock(return_value=iter(rows))
    return result


async def test_catalog_includes_unassigned_organization_and_never_selects_secrets():
    session = AsyncMock()
    row = catalog_row()
    session.execute.return_value = mapped_result([row])
    session.scalar.return_value = 75
    page = await list_tenant_databases(
        session,
        search=" 50%_ ",
        limit=50,
        offset=50,
        tenant_id=row["tenant_id"],
    )
    assert page.total == 75 and page.offset == 50
    assert page.items[0].placement_status is None
    for call in (session.execute.await_args, session.scalar.await_args):
        compiled = call.args[0].compile(dialect=postgresql.dialect())
        assert row["tenant_id"] in compiled.params.values()
        assert "50/%/_" in compiled.params.values()
        assert "secret_ref" not in str(compiled)
    sql = str(session.execute.await_args.args[0])
    assert "LEFT OUTER JOIN tenant_database_placements" in sql
    assert "database_clusters.host" not in sql


def app_for(monkeypatch, session, *, operator):
    app = FastAPI()
    app.include_router(tdm_admin.router)
    user = User(id=uuid4(), full_name="Проверка", is_active=True)
    monkeypatch.setattr(
        tdm_admin, "_configured_platform_operator_ids", lambda: {user.id} if operator else set()
    )

    async def current_user():
        return user

    async def core_session():
        yield session

    app.dependency_overrides[tdm_admin.get_core_current_user] = current_user
    app.dependency_overrides[tdm_admin.get_core_db_session] = core_session
    return app


@pytest.mark.parametrize("path", ["/tenants", "/clusters", "/operations"])
async def test_operator_catalog_denies_ordinary_user_before_read(monkeypatch, path):
    session = AsyncMock()
    app = app_for(monkeypatch, session, operator=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/platform/tdm" + path)
    assert response.status_code == 403
    session.execute.assert_not_awaited()
    session.scalar.assert_not_awaited()


async def test_operator_catalog_returns_only_public_fields(monkeypatch):
    session = AsyncMock()
    row = catalog_row()
    session.execute.return_value = mapped_result([row])
    session.scalar.return_value = 1
    app = app_for(monkeypatch, session, operator=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/platform/tdm/tenants", params={"tenant_id": str(row["tenant_id"])}
        )
    assert response.status_code == 200
    assert response.json()["items"][0]["organization_name"] == row["organization_name"]
    assert "secret" not in response.text


async def test_cluster_catalog_does_not_expose_connection_fields(monkeypatch):
    session = AsyncMock()
    row = {
        "id": uuid4(),
        "code": "cluster-a",
        "is_active": True,
        "host": "private-host",
        "provisioning_secret_ref": "private-reference",
    }
    session.execute.return_value = mapped_result([row])
    app = app_for(monkeypatch, session, operator=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/platform/tdm/clusters")
    assert response.status_code == 200
    assert response.json() == [{"id": str(row["id"]), "code": "cluster-a", "is_active": True}]
    sql = str(session.execute.await_args.args[0])
    assert "secret_ref" not in sql and "database_clusters.host" not in sql


async def test_operation_history_filters_and_returns_organization_name(monkeypatch):
    session = AsyncMock()
    operation = TenantDatabaseOperation(
        id=uuid4(),
        tenant_id=uuid4(),
        placement_id=uuid4(),
        operation_type="backup",
        status="succeeded",
        attempt_count=1,
        max_attempts=8,
        created_at=datetime.now(UTC),
    )
    session.execute.return_value = [(operation, "Первая организация")]
    app = app_for(monkeypatch, session, operator=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/platform/tdm/operations",
            params={
                "tenant_id": str(operation.tenant_id),
                "operation_type": "backup",
                "status": "succeeded",
                "limit": 51,
                "offset": 50,
            },
        )
    assert response.status_code == 200
    assert response.json()[0]["organization_name"] == "Первая организация"
    compiled = session.execute.await_args.args[0].compile(dialect=postgresql.dialect())
    assert all(
        value in compiled.params.values()
        for value in (
            operation.tenant_id,
            "backup",
            "succeeded",
            51,
            50,
        )
    )


@pytest.mark.parametrize(
    "params", [{"status": "unknown"}, {"operation_type": "unknown"}, {"offset": -1}]
)
async def test_history_rejects_invalid_filters(monkeypatch, params):
    session = AsyncMock()
    app = app_for(monkeypatch, session, operator=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/platform/tdm/operations", params=params)
    assert response.status_code == 422
    session.execute.assert_not_awaited()
