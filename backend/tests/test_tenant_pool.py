"""Реальные подключения только к crystal_crm_test: лимиты и освобождение пулов."""

import asyncio
import socket
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_session_factory
from app.core.tenant import TenantContext
from app.platform_core.database_registry.maintenance import run_pool_maintenance
from app.platform_core.database_registry.models import TenantDatabasePlacement
from app.platform_core.database_registry.pool import (
    TenantEnginePoolManager,
    TenantEnginePoolSettings,
)
from app.platform_core.database_registry.resolver import TenantDatabaseResolver
from app.platform_core.database_registry.runtime import create_secret_provider


def placement() -> TenantDatabasePlacement:
    return TenantDatabasePlacement(
        tenant_id=uuid4(),
        cluster_id=uuid4(),
        database_name="crystal_crm_test",
        status="ready",
        placement_version=1,
        credential_version=1,
    )


async def factory_for(
    manager: TenantEnginePoolManager, target: TenantDatabasePlacement
) -> async_sessionmaker[AsyncSession]:
    database_url = get_settings().database_url
    assert database_url is not None
    url = make_url(database_url)
    assert url.database == "crystal_crm_test" and url.host in {"localhost", "127.0.0.1"}
    return await manager.get_session_factory(
        context=TenantContext(target.tenant_id, uuid4(), "owner"),
        placement=target,
        database_url=url,
    )


async def test_tenant_pool_shares_concurrent_factory_and_enforces_limit() -> None:
    manager = TenantEnginePoolManager(
        TenantEnginePoolSettings(
            pool_size=1,
            max_overflow=0,
            pool_timeout_seconds=0.1,
        )
    )
    try:
        target = placement()
        factories = await asyncio.gather(*(factory_for(manager, target) for _ in range(12)))
        assert all(factory is factories[0] for factory in factories)
        async with factories[0]() as first, factories[0]() as second:
            assert await first.scalar(text("SELECT 1")) == 1
            with pytest.raises(PoolTimeoutError):
                await second.execute(text("SELECT 1"))
        async with factories[0]() as available:
            assert await available.scalar(text("SELECT 1")) == 1
    finally:
        await manager.dispose()


@pytest.mark.parametrize("version", ["placement_version", "credential_version"])
async def test_tenant_pool_version_change_closes_old_idle_connection(version: str) -> None:
    manager = TenantEnginePoolManager()
    try:
        target = placement()
        old = await factory_for(manager, target)
        async with old() as session:
            old_pid = await session.scalar(text("SELECT pg_backend_pid()"))
        setattr(target, version, 2)
        new = await factory_for(manager, target)
        assert new is not old
        async with new() as session:
            assert await session.scalar(text("SELECT pg_backend_pid()")) != old_pid
            assert (
                await session.scalar(
                    text("SELECT count(*) FROM pg_stat_activity WHERE pid=:pid"), {"pid": old_pid}
                )
                == 0
            )
    finally:
        await manager.dispose()


async def test_tenant_pool_lru_keeps_active_query_and_releases_idle_connection() -> None:
    manager = TenantEnginePoolManager(replace(TenantEnginePoolSettings(), max_cached_engines=1))
    try:
        first = await factory_for(manager, placement())
        async with first() as session:
            assert await session.scalar(text("SELECT 1")) == 1
            second = await factory_for(manager, placement())
            # Вытеснение не обрывает уже выданное соединение во время запроса.
            assert await session.scalar(text("SELECT 2")) == 2
        async with second() as session:
            second_pid = await session.scalar(text("SELECT pg_backend_pid()"))
        third = await factory_for(manager, placement())
        async with third() as session:
            assert (
                await session.scalar(
                    text("SELECT count(*) FROM pg_stat_activity WHERE pid=:pid"),
                    {"pid": second_pid},
                )
                == 0
            )
    finally:
        await manager.dispose()


async def test_pool_maintenance_closes_idle_connection_without_next_request() -> None:
    manager = TenantEnginePoolManager(replace(TenantEnginePoolSettings(), idle_ttl_seconds=1))
    resolver = TenantDatabaseResolver(
        core_session_factory=get_core_session_factory(),
        secret_provider=create_secret_provider(get_settings()),
        pool_manager=manager,
    )
    stop = asyncio.Event()
    try:
        factory = await factory_for(manager, placement())
        async with factory() as session:
            idle_pid = await session.scalar(text("SELECT pg_backend_pid()"))
        with patch("app.platform_core.database_registry.pool.monotonic", return_value=float("inf")):
            task = asyncio.create_task(run_pool_maintenance(stop, resolver, get_settings()))
            try:
                async with get_core_session_factory()() as observer:
                    async with asyncio.timeout(5):
                        while await observer.scalar(
                            text("SELECT count(*) FROM pg_stat_activity WHERE pid=:pid"),
                            {"pid": idle_pid},
                        ):
                            # Обновляем снимок статистики PostgreSQL между проверками.
                            await observer.rollback()
                            await asyncio.sleep(0.01)
                stop.set()
            finally:
                stop.set()
                await task
    finally:
        await resolver.dispose()
        await dispose_core_database()


async def terminate_test_connection(control: AsyncSession, pid: int) -> None:
    # Закрываем только своё соединение, созданное тестом в crystal_crm_test.
    assert (
        await control.scalar(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE pid=:pid AND datname='crystal_crm_test' "
                "AND datname=current_database() AND usename=current_user "
                "AND pid <> pg_backend_pid()"
            ),
            {"pid": pid},
        )
        is True
    )


async def test_tenant_pool_pre_ping_replaces_terminated_idle_connection() -> None:
    manager = TenantEnginePoolManager()
    try:
        target = placement()
        factory = await factory_for(manager, target)
        async with factory() as session:
            old_pid = await session.scalar(text("SELECT pg_backend_pid()"))
        control_factory = await factory_for(manager, placement())
        async with control_factory() as control:
            await terminate_test_connection(control, old_pid)
        assert await factory_for(manager, target) is factory
        async with factory() as session:
            assert await session.scalar(text("SELECT pg_backend_pid()")) != old_pid
            assert await session.scalar(text("SELECT 1")) == 1
    finally:
        await manager.dispose()


async def test_tenant_pool_requires_rollback_after_active_connection_loss() -> None:
    manager = TenantEnginePoolManager()
    try:
        factory = await factory_for(manager, placement())
        control_factory = await factory_for(manager, placement())
        async with factory() as session:
            pid = await session.scalar(text("SELECT pg_backend_pid()"))
            async with control_factory() as control:
                await terminate_test_connection(control, pid)
            with pytest.raises(DBAPIError) as failure:
                await session.execute(text("SELECT 1"))
            assert failure.value.connection_invalidated
            # Прерванная транзакция не повторяется незаметно для вызывающего кода.
            await session.rollback()
            assert await session.scalar(text("SELECT pg_backend_pid()")) != pid
    finally:
        await manager.dispose()


async def test_tenant_pool_recovers_after_connection_refused() -> None:
    manager = TenantEnginePoolManager()
    try:
        target = placement()
        url = make_url(get_settings().database_url or "")
        assert url.database == "crystal_crm_test" and url.host in {"localhost", "127.0.0.1"}
        # Занимаем локальный порт без listen: не трогаем работающий PostgreSQL.
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            failed = await manager.get_session_factory(
                context=TenantContext(target.tenant_id, uuid4(), "owner"),
                placement=target,
                database_url=url.set(host="127.0.0.1", port=reserved.getsockname()[1]),
            )
            async with failed() as session:
                with pytest.raises(OSError):
                    await session.execute(text("SELECT 1"))
        target.placement_version += 1
        restored = await factory_for(manager, target)
        async with restored() as session:
            assert await session.scalar(text("SELECT 1")) == 1
    finally:
        await manager.dispose()


async def test_tenant_pool_failed_replacement_releases_evicted_connection() -> None:
    manager = TenantEnginePoolManager(replace(TenantEnginePoolSettings(), max_cached_engines=1))
    old = await factory_for(manager, placement())
    try:
        async with old() as session:
            old_pid = await session.scalar(text("SELECT pg_backend_pid()"))
        with (
            patch(
                "app.platform_core.database_registry.pool.create_async_engine",
                side_effect=ValueError("Некорректная конфигурация нового пула"),
            ),
            pytest.raises(ValueError),
        ):
            await factory_for(manager, placement())
        restored = await factory_for(manager, placement())
        async with restored() as session:
            assert (
                await session.scalar(
                    text("SELECT count(*) FROM pg_stat_activity WHERE pid=:pid"), {"pid": old_pid}
                )
                == 0
            )
    finally:
        # Старый пул мог быть удалён из кэша до ошибки его замены.
        await old.kw["bind"].dispose()
        await manager.dispose()
