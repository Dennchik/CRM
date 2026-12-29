"""Bounded async Engine/session-factory cache for tenant databases."""

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from time import monotonic
from uuid import UUID

from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.core.tenant import TenantContext
from app.platform_core.database_registry.models import TenantDatabasePlacement


@dataclass(frozen=True, slots=True)
class TenantEnginePoolSettings:
    max_cached_engines: int = 8
    pool_size: int = 1
    max_overflow: int = 1
    pool_timeout_seconds: float = 5.0
    pool_recycle_seconds: int = 1800
    idle_ttl_seconds: int = 300

    @classmethod
    def from_settings(cls, settings: Settings) -> "TenantEnginePoolSettings":
        return cls(
            max_cached_engines=settings.tenant_db_max_cached_engines,
            pool_size=settings.tenant_db_pool_size,
            max_overflow=settings.tenant_db_max_overflow,
            pool_timeout_seconds=settings.tenant_db_pool_timeout_seconds,
            pool_recycle_seconds=settings.tenant_db_pool_recycle_seconds,
            idle_ttl_seconds=settings.tenant_db_idle_ttl_seconds,
        )


@dataclass(slots=True)
class _PoolEntry:
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    last_used_at: float


_PoolKey = tuple[UUID, UUID, str, int, int]


class TenantEnginePoolManager:
    """LRU/TTL pool cache. Caller must supply a server-verified TenantContext."""

    def __init__(self, settings: TenantEnginePoolSettings | None = None) -> None:
        self._settings = settings or TenantEnginePoolSettings()
        if self._settings.max_cached_engines < 1:
            raise ValueError("max_cached_engines должен быть не меньше 1.")
        if self._settings.pool_size < 1 or self._settings.max_overflow < 0:
            raise ValueError("Некорректный размер Tenant DB connection pool.")
        if self._settings.pool_timeout_seconds <= 0 or self._settings.pool_recycle_seconds < 1:
            raise ValueError("Некорректные timeout/recycle параметры Tenant DB pool.")
        if self._settings.idle_ttl_seconds < 1:
            raise ValueError("idle_ttl_seconds должен быть не меньше 1.")
        self._entries: OrderedDict[_PoolKey, _PoolEntry] = OrderedDict()
        self._lock = asyncio.Lock()

    async def get_session_factory(
        self,
        *,
        context: TenantContext,
        placement: TenantDatabasePlacement,
        database_url: URL,
    ) -> async_sessionmaker[AsyncSession]:
        if context.tenant_id != placement.tenant_id:
            raise PermissionError("Tenant DB placement не соответствует verified TenantContext.")
        if placement.status != "ready":
            raise RuntimeError("Tenant DB placement не находится в состоянии ready.")

        key: _PoolKey = (
            placement.tenant_id,
            placement.cluster_id,
            placement.database_name,
            placement.placement_version,
            placement.credential_version,
        )
        engines_to_dispose: list[AsyncEngine] = []
        try:
            async with self._lock:
                now = monotonic()
                engines_to_dispose.extend(self._evict_idle_locked(now))

                # A placement or credential version change invalidates every old pool
                # for this tenant before the new factory is published.
                stale_keys = [
                    cached_key
                    for cached_key in self._entries
                    if cached_key[0] == placement.tenant_id and cached_key != key
                ]
                for stale_key in stale_keys:
                    engines_to_dispose.append(self._entries.pop(stale_key).engine)

                entry = self._entries.get(key)
                if entry is not None:
                    entry.last_used_at = now
                    self._entries.move_to_end(key)
                    factory = entry.session_factory
                else:
                    while len(self._entries) >= self._settings.max_cached_engines:
                        _, evicted = self._entries.popitem(last=False)
                        engines_to_dispose.append(evicted.engine)
                    engine = create_async_engine(
                        database_url,
                        pool_size=self._settings.pool_size,
                        max_overflow=self._settings.max_overflow,
                        pool_timeout=self._settings.pool_timeout_seconds,
                        pool_recycle=self._settings.pool_recycle_seconds,
                        pool_pre_ping=True,
                    )
                    factory = async_sessionmaker(engine, expire_on_commit=False)
                    self._entries[key] = _PoolEntry(
                        engine=engine, session_factory=factory, last_used_at=now
                    )

        finally:
            for engine in engines_to_dispose:
                await engine.dispose()
        return factory

    async def evict_idle(self) -> int:
        async with self._lock:
            engines = self._evict_idle_locked(monotonic())
        for engine in engines:
            await engine.dispose()
        return len(engines)

    async def invalidate_tenant(self, tenant_id: UUID) -> int:
        async with self._lock:
            keys = [key for key in self._entries if key[0] == tenant_id]
            engines = [self._entries.pop(key).engine for key in keys]
        for engine in engines:
            await engine.dispose()
        return len(engines)

    async def dispose(self) -> None:
        async with self._lock:
            engines = [entry.engine for entry in self._entries.values()]
            self._entries.clear()
        for engine in engines:
            await engine.dispose()

    def _evict_idle_locked(self, now: float) -> list[AsyncEngine]:
        ttl = self._settings.idle_ttl_seconds
        expired = [key for key, entry in self._entries.items() if now - entry.last_used_at >= ttl]
        return [self._entries.pop(key).engine for key in expired]
