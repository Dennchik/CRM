"""Resolve a tenant's database session factory through the Core control plane."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.tenant import TenantContext
from app.platform_core.database_registry.connection import (
    build_tenant_database_url,
)
from app.platform_core.database_registry.pool import TenantEnginePoolManager
from app.platform_core.database_registry.ports import SecretProvider
from app.platform_core.database_registry.service import get_ready_tenant_placement


class TenantDatabaseResolver:
    def __init__(
        self,
        *,
        core_session_factory: async_sessionmaker[AsyncSession],
        secret_provider: SecretProvider,
        pool_manager: TenantEnginePoolManager,
    ) -> None:
        self._core_session_factory = core_session_factory
        self._secret_provider = secret_provider
        self._pool_manager = pool_manager

    async def get_session_factory(self, context: TenantContext) -> async_sessionmaker[AsyncSession]:
        # Resolve placement in Core, then release the Core connection before
        # calling the secret provider or opening a Tenant DB pool.
        async with self._core_session_factory() as session:
            placement, cluster = await get_ready_tenant_placement(session, context.tenant_id)
            secret_ref = placement.secret_ref

        credentials = await self._secret_provider.resolve(secret_ref)
        database_url = build_tenant_database_url(cluster, placement, credentials)
        return await self._pool_manager.get_session_factory(
            context=context,
            placement=placement,
            database_url=database_url,
        )

    async def invalidate_tenant(self, tenant_id: UUID) -> int:
        return await self._pool_manager.invalidate_tenant(tenant_id)

    async def evict_idle(self) -> int:
        """Освобождает простаивающие пулы, даже если новых запросов больше нет."""
        return await self._pool_manager.evict_idle()

    async def get_background_session_factory(
        self, tenant_id: UUID
    ) -> async_sessionmaker[AsyncSession]:
        """Внутренний доступ Worker к ready placement; не используется HTTP-зависимостями."""
        return await self.get_session_factory(
            TenantContext(tenant_id=tenant_id, user_id=UUID(int=0), role_code="system")
        )

    async def dispose(self) -> None:
        await self._pool_manager.dispose()
