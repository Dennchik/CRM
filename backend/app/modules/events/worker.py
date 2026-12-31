import asyncio
import logging
from dataclasses import dataclass
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.modules.events.service import (
    claim_pending_deliveries,
    dispatch_pending_events,
    process_delivery,
)
from app.modules.relationships.retention import purge_configured_relationship_data

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WorkerCycleResult:
    events_dispatched: int = 0
    deliveries_created: int = 0
    deliveries_claimed: int = 0
    deliveries_delivered: int = 0
    deliveries_retried: int = 0
    deliveries_dead: int = 0
    deliveries_deferred: int = 0


async def run_worker_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    worker_id: str,
    settings: Settings,
    expected_tenant_id: UUID | None = None,
) -> WorkerCycleResult:
    async with session_factory() as session:
        async with session.begin():
            events_dispatched, deliveries_created = await dispatch_pending_events(
                session, batch_size=settings.event_worker_batch_size
            )

    async with session_factory() as session:
        async with session.begin():
            delivery_ids = await claim_pending_deliveries(
                session,
                worker_id=worker_id,
                batch_size=settings.event_worker_batch_size,
                lease_seconds=settings.event_worker_lease_seconds,
                max_attempts=settings.event_worker_max_attempts,
            )

    delivered = retried = dead = deferred = 0
    for delivery_id in delivery_ids:
        result = await process_delivery(
            session_factory,
            delivery_id=delivery_id,
            worker_id=worker_id,
            max_attempts=settings.event_worker_max_attempts,
            retry_base_seconds=settings.event_worker_retry_base_seconds,
            retry_max_seconds=settings.event_worker_retry_max_seconds,
            expected_tenant_id=expected_tenant_id,
        )
        delivered += result == "delivered"
        retried += result == "retry"
        dead += result == "dead"
        deferred += result == "deferred"

    return WorkerCycleResult(
        events_dispatched=events_dispatched,
        deliveries_created=deliveries_created,
        deliveries_claimed=len(delivery_ids),
        deliveries_delivered=delivered,
        deliveries_retried=retried,
        deliveries_dead=dead,
        deliveries_deferred=deferred,
    )


async def run_worker(
    stop_event: asyncio.Event,
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
) -> None:
    """Долгоживущий DB-backed worker с корректным выходом по stop_event."""
    worker_id = f"crystal-worker-{uuid4()}"
    last_retention = 0.0
    logger.info("event_worker.started worker_id=%s", worker_id)
    try:
        while not stop_event.is_set():
            try:
                result = await run_worker_cycle(
                    session_factory, worker_id=worker_id, settings=settings
                )
                if result.events_dispatched or result.deliveries_claimed:
                    logger.info(
                        "event_worker.cycle worker_id=%s dispatched=%s created=%s "
                        "claimed=%s delivered=%s retried=%s dead=%s",
                        worker_id,
                        result.events_dispatched,
                        result.deliveries_created,
                        result.deliveries_claimed,
                        result.deliveries_delivered,
                        result.deliveries_retried,
                        result.deliveries_dead,
                    )
            except Exception as exc:
                logger.exception(
                    "event_worker.cycle_failed worker_id=%s error_type=%s",
                    worker_id,
                    type(exc).__name__,
                )

            current = monotonic()
            if current - last_retention >= settings.relationship_retention_interval_seconds:
                try:
                    async with session_factory() as session:
                        async with session.begin():
                            retention_result = await purge_configured_relationship_data(session)
                    if retention_result.events_deleted or retention_result.relationships_deleted:
                        logger.info(
                            "event_worker.retention worker_id=%s events_deleted=%s "
                            "relationships_deleted=%s",
                            worker_id,
                            retention_result.events_deleted,
                            retention_result.relationships_deleted,
                        )
                except Exception as exc:
                    logger.exception(
                        "event_worker.retention_failed worker_id=%s error_type=%s",
                        worker_id,
                        type(exc).__name__,
                    )
                last_retention = current

            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=settings.event_worker_poll_interval_seconds
                )
            except TimeoutError:
                continue
    finally:
        logger.info("event_worker.stopped worker_id=%s", worker_id)
