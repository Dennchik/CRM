from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.operations import (
    claim_due_operations,
    complete_operation,
    fail_operation,
    heartbeat_operation,
)
from app.platform_core.database_registry.provisioner import (
    TenantDatabaseProvisioner,
    TenantProvisioningError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TDMOperation:
    id: UUID
    tenant_id: UUID
    placement_id: UUID
    operation_type: str
    payload: dict[str, object]


class TDMOperationHandler(Protocol):
    async def execute(self, operation: TDMOperation) -> dict[str, object]:
        ...


class TenantProvisionOperationHandler:
    def __init__(
        self,
        *,
        core_session_factory: async_sessionmaker[AsyncSession],
        provisioner: TenantDatabaseProvisioner,
    ) -> None:
        self._core_session_factory = core_session_factory
        self._provisioner = provisioner

    async def execute(self, operation: TDMOperation) -> dict[str, object]:
        if operation.operation_type != "provision":
            raise TenantProvisioningError(
                "unsupported_operation",
                "This worker release does not support the requested operation type.",
                retryable=False,
            )

        async with self._core_session_factory() as session:
            placement = await session.get(TenantDatabasePlacement, operation.placement_id)
            if placement is None or placement.tenant_id != operation.tenant_id:
                raise TenantProvisioningError(
                    "placement_not_found",
                    "Tenant database placement does not exist for this operation.",
                    retryable=False,
                )
            if placement.status not in {"provisioning", "ready"}:
                raise TenantProvisioningError(
                    "placement_state_conflict",
                    "Tenant database placement is not in a provisionable state.",
                    retryable=False,
                )
            cluster = await session.get(DatabaseCluster, placement.cluster_id)
            if cluster is None or not cluster.is_active:
                raise TenantProvisioningError(
                    "cluster_unavailable",
                    "Tenant database cluster is missing or inactive.",
                )

        result = await self._provisioner.provision(cluster, placement)
        return {
            "database_created": result.database_created,
            "schema_revision": result.schema_revision,
        }


async def _heartbeat_loop(
    stop_event: asyncio.Event,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    operation_id: UUID,
    worker_id: str,
    lease_seconds: int,
    interval_seconds: int = 30,
) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            return
        except TimeoutError:
            pass
        async with session_factory() as session:
            async with session.begin():
                renewed = await heartbeat_operation(
                    session,
                    operation_id=operation_id,
                    worker_id=worker_id,
                    lease_seconds=lease_seconds,
                )
        if not renewed:
            return


async def _process_operation(
    session_factory: async_sessionmaker[AsyncSession],
    handler: TDMOperationHandler,
    operation: TDMOperation,
    *,
    worker_id: str,
    lease_seconds: int,
    retry_base_seconds: int,
    retry_max_seconds: int,
) -> None:
    heartbeat_stop = asyncio.Event()
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop(
            heartbeat_stop,
            session_factory,
            operation_id=operation.id,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
        )
    )
    try:
        result = await handler.execute(operation)
    except TenantProvisioningError as exc:
        async with session_factory() as session:
            async with session.begin():
                state = await fail_operation(
                    session,
                    operation_id=operation.id,
                    worker_id=worker_id,
                    error_code=exc.code,
                    safe_message=str(exc),
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                    retryable=exc.retryable,
                )
                if state == "failed":
                    placement = await session.scalar(
                        select(TenantDatabasePlacement)
                        .where(TenantDatabasePlacement.id == operation.placement_id)
                        .with_for_update()
                    )
                    if placement is not None and placement.status == "provisioning":
                        placement.status = "failed"
        logger.warning(
            "tdm.operation_failed operation_id=%s error_code=%s state=%s",
            operation.id,
            exc.code,
            state,
        )
    except Exception as exc:
        async with session_factory() as session:
            async with session.begin():
                state = await fail_operation(
                    session,
                    operation_id=operation.id,
                    worker_id=worker_id,
                    error_code="unexpected_provisioning_error",
                    safe_message="Tenant provisioning failed unexpectedly.",
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                )
        logger.error(
            "tdm.operation_failed operation_id=%s error_type=%s state=%s",
            operation.id,
            type(exc).__name__,
            state,
        )
    else:
        async with session_factory() as session:
            async with session.begin():
                completed = await complete_operation(
                    session,
                    operation_id=operation.id,
                    worker_id=worker_id,
                    result=result,
                )
                if completed:
                    placement = await session.scalar(
                        select(TenantDatabasePlacement)
                        .where(TenantDatabasePlacement.id == operation.placement_id)
                        .with_for_update()
                    )
                    if placement is not None and placement.status == "provisioning":
                        placement.status = "ready"
                        placement.ready_at = datetime.now(UTC)
        if completed:
            logger.info(
                "tdm.operation_succeeded operation_id=%s tenant_id=%s",
                operation.id,
                operation.tenant_id,
            )
    finally:
        heartbeat_stop.set()
        await asyncio.gather(heartbeat_task, return_exceptions=True)


async def run_tdm_worker_cycle(
    session_factory: async_sessionmaker[AsyncSession],
    handler: TDMOperationHandler,
    *,
    worker_id: str,
    batch_size: int = 2,
    lease_seconds: int = 1800,
    retry_base_seconds: int = 10,
    retry_max_seconds: int = 3600,
) -> int:
    async with session_factory() as session:
        async with session.begin():
            claimed = await claim_due_operations(
                session,
                worker_id=worker_id,
                batch_size=batch_size,
                lease_seconds=lease_seconds,
                operation_types={"provision"},
            )
            operations = [
                TDMOperation(
                    id=item.id,
                    tenant_id=item.tenant_id,
                    placement_id=item.placement_id,
                    operation_type=item.operation_type,
                    payload=dict(item.payload),
                )
                for item in claimed
            ]

    if operations:
        await asyncio.gather(
            *(
                _process_operation(
                    session_factory,
                    handler,
                    operation,
                    worker_id=worker_id,
                    lease_seconds=lease_seconds,
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                )
                for operation in operations
            )
        )
    return len(operations)


async def run_tdm_worker(
    stop_event: asyncio.Event,
    session_factory: async_sessionmaker[AsyncSession],
    handler: TDMOperationHandler,
    *,
    poll_interval_seconds: float = 2.0,
    batch_size: int = 2,
    lease_seconds: int = 1800,
    retry_base_seconds: int = 10,
    retry_max_seconds: int = 3600,
) -> None:
    worker_id = f"crystal-tdm-{uuid4()}"
    logger.info("tdm.worker_started worker_id=%s", worker_id)
    try:
        while not stop_event.is_set():
            try:
                processed = await run_tdm_worker_cycle(
                    session_factory,
                    handler,
                    worker_id=worker_id,
                    batch_size=batch_size,
                    lease_seconds=lease_seconds,
                    retry_base_seconds=retry_base_seconds,
                    retry_max_seconds=retry_max_seconds,
                )
                if processed == 0:
                    try:
                        await asyncio.wait_for(
                            stop_event.wait(), timeout=poll_interval_seconds
                        )
                    except TimeoutError:
                        continue
            except Exception as exc:
                logger.error(
                    "tdm.worker_cycle_failed worker_id=%s error_type=%s",
                    worker_id,
                    type(exc).__name__,
                )
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=poll_interval_seconds)
                except TimeoutError:
                    continue
    finally:
        logger.info("tdm.worker_stopped worker_id=%s", worker_id)
