"""Срок жизни обслуживания пулов при отключённой обработке событий."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.datastructures import State

from app.core.tenant import TenantContext
from app.main import app, lifespan
from app.platform_core.database_registry.models import TenantDatabasePlacement
from app.platform_core.database_registry.pool import (
    TenantEnginePoolManager,
    TenantEnginePoolSettings,
)
from app.platform_core.database_registry.resolver import TenantDatabaseResolver


class PoolMaintenanceLifespanTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_pool_construction_disposes_already_evicted_engine(self) -> None:
        manager = TenantEnginePoolManager(TenantEnginePoolSettings(max_cached_engines=1))
        engine = AsyncMock(spec=AsyncEngine)
        tenant_id = uuid4()
        target = TenantDatabasePlacement(
            tenant_id=tenant_id,
            cluster_id=uuid4(),
            database_name="never_connected",
            status="ready",
            placement_version=1,
            credential_version=1,
        )
        context = TenantContext(tenant_id, uuid4(), "owner")
        url = URL.create("postgresql+asyncpg", database="never_connected")
        with patch(
            "app.platform_core.database_registry.pool.create_async_engine",
            side_effect=[engine, ValueError("Новый пул создать не удалось")],
        ):
            try:
                await manager.get_session_factory(
                    context=context, placement=target, database_url=url
                )
                target.credential_version = 2
                with self.assertRaises(ValueError):
                    await manager.get_session_factory(
                        context=context, placement=target, database_url=url
                    )
                engine.dispose.assert_awaited_once()
            finally:
                await manager.dispose()

    async def test_pool_cleanup_runs_without_event_worker_and_stops_before_dispose(self) -> None:
        called = asyncio.Event()
        resolver = AsyncMock(spec=TenantDatabaseResolver)

        async def evict() -> int:
            called.set()
            return 0

        resolver.evict_idle.side_effect = evict
        settings = SimpleNamespace(
            ensure_runtime_config=Mock(),
            log_level="WARNING",
            tdm_worker_enabled=False,
            core_database_url="configured",
            event_worker_enabled=False,
            tenant_db_idle_ttl_seconds=300,
            event_worker_shutdown_timeout_seconds=1,
        )
        with (
            patch.object(app, "state", State()),
            patch("app.main.get_settings", return_value=settings),
            patch("app.main.configure_logging"),
            patch("app.main.create_tenant_database_resolver", return_value=resolver),
            patch("app.main.dispose_core_database", new_callable=AsyncMock),
            patch("app.main.dispose_database", new_callable=AsyncMock),
            patch("app.main.run_core_worker", new_callable=AsyncMock) as core_worker,
            patch("app.main.run_tenant_worker", new_callable=AsyncMock) as tenant_worker,
        ):
            async with lifespan(app):
                await asyncio.wait_for(called.wait(), timeout=1)
                resolver.dispose.assert_not_awaited()
            resolver.dispose.assert_awaited_once()
            core_worker.assert_not_awaited()
            tenant_worker.assert_not_awaited()
            self.assertFalse(
                any(
                    task.get_name() == "crystal-tenant-pool-maintenance" and not task.done()
                    for task in asyncio.all_tasks()
                )
            )
