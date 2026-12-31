"""Обработка бизнес-событий в отдельных базах активных организаций."""

import asyncio
import logging
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.modules.events.worker import run_worker_cycle
from app.modules.relationships.retention import purge_configured_relationship_data
from app.platform_core.database_registry.models import TenantDatabasePlacement
from app.platform_core.database_registry.resolver import TenantDatabaseResolver
from app.platform_core.identity.models import Organization

logger = logging.getLogger(__name__)


async def run_tenant_worker(
    stop_event: asyncio.Event,
    core_session_factory: async_sessionmaker[AsyncSession],
    resolver: TenantDatabaseResolver,
    settings: Settings,
) -> None:
    """Обходит ready-базы порциями; ошибка одной организации не останавливает остальные."""
    worker_id = f"crystal-tenant-worker-{uuid4()}"
    cursor: UUID | None = None
    next_retention = 0.0
    retention_round = False

    async def process_tenant(tenant_id: UUID) -> None:
        try:
            factory = await resolver.get_background_session_factory(tenant_id)
            await run_worker_cycle(
                factory, worker_id=worker_id, settings=settings, expected_tenant_id=tenant_id
            )
            if retention_round:
                async with factory() as session, session.begin():
                    await purge_configured_relationship_data(session)
        except Exception as exc:
            logger.warning(
                "tenant_worker.failed tenant_id=%s error_type=%s", tenant_id, type(exc).__name__
            )

    while not stop_event.is_set():
        try:
            if cursor is None:
                retention_round = monotonic() >= next_retention
            statement = (
                select(TenantDatabasePlacement.tenant_id)
                .join(Organization, Organization.id == TenantDatabasePlacement.tenant_id)
                .where(TenantDatabasePlacement.status == "ready", Organization.is_active.is_(True))
                .order_by(TenantDatabasePlacement.tenant_id)
                .limit(settings.tenant_db_max_cached_engines)
            )
            if cursor is not None:
                statement = statement.where(TenantDatabasePlacement.tenant_id > cursor)
            async with core_session_factory() as session:
                tenants = list((await session.scalars(statement)).all())
            if tenants:
                await asyncio.gather(*(process_tenant(tenant_id) for tenant_id in tenants))
                cursor = tenants[-1]
            else:
                cursor = None
                if retention_round:
                    next_retention = monotonic() + settings.relationship_retention_interval_seconds
        except Exception as exc:
            logger.warning("tenant_worker.registry_failed error_type=%s", type(exc).__name__)
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=settings.event_worker_poll_interval_seconds
            )
        except TimeoutError:
            continue
