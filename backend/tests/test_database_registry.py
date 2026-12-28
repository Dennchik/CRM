import json
from uuid import uuid4

import pytest
from sqlalchemy.engine import URL

from app.core.tenant import TenantContext
from app.platform_core.database_registry.connection import build_tenant_database_url
from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
from app.platform_core.database_registry.pool import (
    TenantEnginePoolManager,
    TenantEnginePoolSettings,
)
from app.platform_core.database_registry.ports import DatabaseCredentials
from app.platform_core.database_registry.secrets import EnvironmentSecretProvider


async def test_environment_secret_provider_resolves_local_credentials(monkeypatch) -> None:
    monkeypatch.setenv(
        "CRYSTAL_TEST_TENANT_DB_SECRET",
        json.dumps({"username": "crystal_runtime", "password": "local-secret"}),
    )
    provider = EnvironmentSecretProvider(environment="test")

    credentials = await provider.resolve("CRYSTAL_TEST_TENANT_DB_SECRET")

    assert credentials.username == "crystal_runtime"
    assert credentials.password == "local-secret"
    assert "local-secret" not in repr(credentials)


async def test_environment_secret_provider_fails_closed_outside_local_test() -> None:
    provider = EnvironmentSecretProvider(environment="staging")

    with pytest.raises(RuntimeError, match="только в local/test"):
        await provider.resolve("CRYSTAL_TENANT_DB_SECRET")


def test_tenant_database_url_keeps_credentials_out_of_repr() -> None:
    cluster = DatabaseCluster(
        id=uuid4(),
        code="local",
        host="127.0.0.1",
        port=5432,
        ssl_mode="disable",
        is_active=True,
    )
    placement = TenantDatabasePlacement(
        id=uuid4(),
        tenant_id=uuid4(),
        cluster_id=cluster.id,
        database_name="tenant_opaque_01",
        secret_ref="CRYSTAL_TENANT_DB_SECRET",
        credential_version=1,
        placement_version=1,
        status="ready",
    )

    url = build_tenant_database_url(
        cluster,
        placement,
        DatabaseCredentials(username="runtime", password="do-not-log-this"),
    )

    assert url.drivername == "postgresql+asyncpg"
    assert url.database == "tenant_opaque_01"
    assert "do-not-log-this" not in repr(url)


async def test_tenant_pool_reuses_and_invalidates_versioned_factories() -> None:
    tenant_id = uuid4()
    context = TenantContext(tenant_id=tenant_id, user_id=uuid4(), role_code="owner")
    placement = TenantDatabasePlacement(
        id=uuid4(),
        tenant_id=tenant_id,
        cluster_id=uuid4(),
        database_name="tenant_opaque_02",
        secret_ref="CRYSTAL_TENANT_DB_SECRET",
        credential_version=1,
        placement_version=1,
        status="ready",
    )
    url = URL.create(
        "postgresql+asyncpg",
        username="runtime",
        password="not-logged",
        host="127.0.0.1",
        database="tenant_opaque_02",
    )
    manager = TenantEnginePoolManager(
        TenantEnginePoolSettings(max_cached_engines=2, idle_ttl_seconds=300)
    )

    try:
        first = await manager.get_session_factory(
            context=context, placement=placement, database_url=url
        )
        reused = await manager.get_session_factory(
            context=context, placement=placement, database_url=url
        )
        assert reused is first

        placement.credential_version = 2
        rotated = await manager.get_session_factory(
            context=context, placement=placement, database_url=url
        )
        assert rotated is not first
        assert await manager.invalidate_tenant(tenant_id) == 1
    finally:
        await manager.dispose()


async def test_tenant_pool_rejects_unverified_tenant_mismatch() -> None:
    context = TenantContext(tenant_id=uuid4(), user_id=uuid4(), role_code="owner")
    placement = TenantDatabasePlacement(
        id=uuid4(),
        tenant_id=uuid4(),
        cluster_id=uuid4(),
        database_name="tenant_opaque_03",
        secret_ref="CRYSTAL_TENANT_DB_SECRET",
        credential_version=1,
        placement_version=1,
        status="ready",
    )
    manager = TenantEnginePoolManager()

    with pytest.raises(PermissionError, match="не соответствует"):
        await manager.get_session_factory(
            context=context,
            placement=placement,
            database_url=URL.create("postgresql+asyncpg", host="127.0.0.1", database="unused"),
        )

    await manager.dispose()
