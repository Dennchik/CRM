from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform_core.database_registry.models import TenantDatabaseOperation

_OPERATION_TYPES = frozenset(
    {
        "provision",
        "migrate",
        "validate",
        "backup",
        "restore",
        "move",
        "decommission",
        "deactivate_membership",
    }
)


class OperationIdempotencyConflict(RuntimeError):
    pass


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def enqueue_operation(
    session: AsyncSession,
    *,
    idempotency_key: str,
    tenant_id: UUID,
    placement_id: UUID,
    operation_type: str,
    payload: dict[str, Any] | None = None,
    operation_id: UUID | None = None,
    requested_by: UUID | None = None,
    correlation_id: UUID | None = None,
    max_attempts: int = 8,
) -> TenantDatabaseOperation:
    """Create one durable operation; repeated identical requests return the same row."""
    if operation_type not in _OPERATION_TYPES:
        raise ValueError(f"Unsupported tenant database operation: {operation_type}")
    if not idempotency_key or len(idempotency_key) > 160:
        raise ValueError("idempotency_key must contain 1..160 characters")
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive")

    operation_payload = payload or {}
    insert_values: dict[str, Any] = {
        "idempotency_key": idempotency_key,
        "tenant_id": tenant_id,
        "placement_id": placement_id,
        "operation_type": operation_type,
        "payload": operation_payload,
        "requested_by": requested_by,
        "correlation_id": correlation_id,
        "max_attempts": max_attempts,
        "status": "queued",
    }
    if operation_id is not None:
        insert_values["id"] = operation_id
    statement = (
        insert(TenantDatabaseOperation)
        .values(**insert_values)
        .on_conflict_do_nothing(index_elements=[TenantDatabaseOperation.idempotency_key])
        .returning(TenantDatabaseOperation.id)
    )
    inserted_operation_id = await session.scalar(statement)
    operation = await session.scalar(
        select(TenantDatabaseOperation)
        .where(TenantDatabaseOperation.idempotency_key == idempotency_key)
        .with_for_update()
    )
    if operation is None:
        raise RuntimeError("Tenant database operation was not persisted")

    if inserted_operation_id is None and (
        (operation_id is not None and operation.id != operation_id)
        or operation.tenant_id != tenant_id
        or operation.placement_id != placement_id
        or operation.operation_type != operation_type
        or operation.payload != operation_payload
    ):
        raise OperationIdempotencyConflict(
            "Idempotency key is already bound to a different operation"
        )
    return operation


async def claim_due_operations(
    session: AsyncSession,
    *,
    worker_id: str,
    batch_size: int = 10,
    lease_seconds: int = 60,
    operation_types: set[str] | None = None,
) -> list[TenantDatabaseOperation]:
    """Claim work with SKIP LOCKED; expired leases are safely reclaimable."""
    if not worker_id or len(worker_id) > 120:
        raise ValueError("worker_id must contain 1..120 characters")
    if not 1 <= batch_size <= 100:
        raise ValueError("batch_size must be between 1 and 100")
    if lease_seconds < 5:
        raise ValueError("lease_seconds must be at least 5")

    now = _utcnow()
    statement = (
        select(TenantDatabaseOperation)
        .where(
            TenantDatabaseOperation.attempt_count < TenantDatabaseOperation.max_attempts,
            or_(
                and_(
                    TenantDatabaseOperation.status.in_({"queued", "retry"}),
                    TenantDatabaseOperation.available_at <= now,
                ),
                and_(
                    TenantDatabaseOperation.status == "running",
                    TenantDatabaseOperation.lease_expires_at <= now,
                ),
            ),
        )
        .order_by(TenantDatabaseOperation.available_at, TenantDatabaseOperation.created_at)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )
    if operation_types:
        statement = statement.where(TenantDatabaseOperation.operation_type.in_(operation_types))
    operations = list((await session.scalars(statement)).all())
    for operation in operations:
        operation.status = "running"
        operation.lease_owner = worker_id
        operation.lease_expires_at = now + timedelta(seconds=lease_seconds)
        operation.started_at = operation.started_at or now
        operation.attempt_count += 1
        operation.error_code = None
        operation.error_message = None
    await session.flush()
    return operations


async def heartbeat_operation(
    session: AsyncSession,
    *,
    operation_id: UUID,
    worker_id: str,
    lease_seconds: int = 60,
) -> bool:
    now = _utcnow()
    result = await session.execute(
        update(TenantDatabaseOperation)
        .where(
            TenantDatabaseOperation.id == operation_id,
            TenantDatabaseOperation.status == "running",
            TenantDatabaseOperation.lease_owner == worker_id,
        )
        .values(lease_expires_at=now + timedelta(seconds=lease_seconds))
        .returning(TenantDatabaseOperation.id)
    )
    return result.scalar_one_or_none() is not None


async def complete_operation(
    session: AsyncSession,
    *,
    operation_id: UUID,
    worker_id: str,
    result: dict[str, Any] | None = None,
) -> bool:
    operation = await session.get(TenantDatabaseOperation, operation_id)
    if operation is not None and operation.operation_type == "decommission":
        from app.platform_core.identity.models import Organization

        # Общий порядок блокировок для запретов, решений и начала/завершения удаления.
        await session.scalar(
            select(Organization)
            .where(
                Organization.id == operation.tenant_id,
            )
            .with_for_update()
        )
    now = _utcnow()
    statement = (
        update(TenantDatabaseOperation)
        .where(
            TenantDatabaseOperation.id == operation_id,
            TenantDatabaseOperation.status == "running",
            TenantDatabaseOperation.lease_owner == worker_id,
        )
        .values(
            status="succeeded",
            result=result or {},
            lease_owner=None,
            lease_expires_at=None,
            completed_at=now,
            error_code=None,
            error_message=None,
        )
    )
    completed = (
        await session.execute(
            statement.returning(
                TenantDatabaseOperation.id,
                TenantDatabaseOperation.tenant_id,
                TenantDatabaseOperation.placement_id,
                TenantDatabaseOperation.operation_type,
                TenantDatabaseOperation.correlation_id,
            )
        )
    ).one_or_none()
    if completed is None:
        return False
    if completed.operation_type == "decommission":
        from app.platform_core.database_registry.deletion_governance import DeletionGovernanceError
        from app.platform_core.database_registry.deletion_models import TenantDeletionApproval

        approval = await session.scalar(
            select(TenantDeletionApproval)
            .where(
                TenantDeletionApproval.operation_id == operation_id,
            )
            .execution_options(populate_existing=True)
        )
        if approval is None or approval.status != "executing":
            raise DeletionGovernanceError(
                "decommission_not_started",
                "Не зафиксировано начало согласованного удаления.",
            )
        approval.status = "executed"
    from app.platform_core.events.schemas import OperationCompleted
    from app.platform_core.events.service import publish_core_event

    await publish_core_event(
        session,
        OperationCompleted(
            tenant_id=completed.tenant_id,
            operation_id=completed.id,
            placement_id=completed.placement_id,
            operation_type=completed.operation_type,
        ),
        event_key=f"tdm-completed:{completed.id}",
        producer="platform.tdm",
        correlation_id=completed.correlation_id,
    )
    return True


async def fail_operation(
    session: AsyncSession,
    *,
    operation_id: UUID,
    worker_id: str,
    error_code: str,
    safe_message: str,
    retry_base_seconds: int = 10,
    retry_max_seconds: int = 3600,
    retryable: bool = True,
) -> str:
    """Persist only a safe error code/message; never store connection details."""
    operation = await session.scalar(
        select(TenantDatabaseOperation)
        .where(
            TenantDatabaseOperation.id == operation_id,
            TenantDatabaseOperation.status == "running",
            TenantDatabaseOperation.lease_owner == worker_id,
        )
        .with_for_update()
    )
    if operation is None:
        return "lease_lost"

    operation.error_code = error_code[:64]
    operation.error_message = safe_message[:500]
    operation.lease_owner = None
    operation.lease_expires_at = None
    if not retryable or operation.attempt_count >= operation.max_attempts:
        operation.status = "failed"
        operation.completed_at = _utcnow()
        return "failed"

    delay = min(retry_base_seconds * (2 ** max(operation.attempt_count - 1, 0)), retry_max_seconds)
    operation.status = "retry"
    operation.available_at = _utcnow() + timedelta(seconds=delay)
    return "retry"
