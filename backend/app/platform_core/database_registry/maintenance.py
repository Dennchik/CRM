"""Освобождение простаивающих подключений независимо от доставки событий."""

import asyncio
import logging

from app.core.config import Settings
from app.platform_core.database_registry.resolver import TenantDatabaseResolver

logger = logging.getLogger(__name__)


async def run_pool_maintenance(
    stop_event: asyncio.Event, resolver: TenantDatabaseResolver, settings: Settings
) -> None:
    interval = min(float(settings.tenant_db_idle_ttl_seconds), 30.0)
    while not stop_event.is_set():
        try:
            evicted = await resolver.evict_idle()
            if evicted:
                logger.info("tenant_pool_maintenance.evicted count=%s", evicted)
        except Exception as exc:
            # Не выводим текст исключения: он может содержать реквизиты подключения.
            logger.warning("tenant_pool_maintenance.failed error_type=%s", type(exc).__name__)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            continue
