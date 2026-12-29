"""Независимая от Tenant DB короткая стадия доставки Core Outbox."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.platform_core.events.service import run_core_cycle

logger = logging.getLogger(__name__)


async def run_core_worker(
    stop_event: asyncio.Event, factory: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    logger.info("core_event_worker.started")
    while not stop_event.is_set():
        try:
            result = await run_core_cycle(factory, settings)
            if result.dispatched or result.retried or result.dead:
                logger.info(
                    "core_event_worker.cycle dispatched=%s retry=%s dead=%s",
                    result.dispatched,
                    result.retried,
                    result.dead,
                )
        except Exception as exc:
            logger.warning("core_event_worker.failed error_type=%s", type(exc).__name__)
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=settings.event_worker_poll_interval_seconds
            )
        except TimeoutError:
            continue
    logger.info("core_event_worker.stopped")
