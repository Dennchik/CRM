"""Согласования удаления: блокировки, неизменяемая цель и граница начала операции."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.platform_core.audit.service import identity_audit_recorder
from app.platform_core.database_registry.deletion_models import (
    TenantDeletionApproval,
    TenantLegalHold,
)
from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabaseOperation,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.operations import enqueue_operation
from app.platform_core.identity.models import Organization, User


class DeletionGovernanceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def configured_operator_ids() -> set[UUID]:
    try:
        result = {
            UUID(value.strip())
            for value in (get_settings().tdm_platform_admin_user_ids or "").split(",")
            if value.strip()
        }
    except ValueError:
        result = set()
    if not result:
        raise DeletionGovernanceError(
            "tdm_admin_not_configured", "Операторы TDM не настроены.", 503
        )
    return result


async def require_active_operator(session: AsyncSession, user_id: UUID) -> None:
    user = await session.get(User, user_id)
    if user_id not in configured_operator_ids() or user is None or not user.is_active:
        raise DeletionGovernanceError(
            "platform_operator_required", "Нужен действующий оператор.", 403
        )


async def _lock_organization(session: AsyncSession, tenant_id: UUID) -> Organization:
    organization = await session.scalar(
        select(Organization)
        .where(Organization.id == tenant_id)
        .execution_options(populate_existing=True)
        .with_for_update()
    )
    if organization is None:
        raise DeletionGovernanceError("tenant_not_found", "Организация не найдена.", 404)
    return organization


async def _no_active_holds(session: AsyncSession, tenant_id: UUID) -> None:
    hold = await session.scalar(
        select(TenantLegalHold.id)
        .where(
            TenantLegalHold.tenant_id == tenant_id,
            TenantLegalHold.released_at.is_(None),
        )
        .limit(1)
    )
    if hold is not None:
        raise DeletionGovernanceError(
            "tenant_legal_hold", "Действует запрет физического удаления баз."
        )


async def create_hold(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    *,
    identifier: UUID,
    reference: str,
    reason: str,
) -> TenantLegalHold:
    await _lock_organization(session, tenant_id)
    await require_active_operator(session, actor_id)
    existing = await session.get(TenantLegalHold, identifier)
    if existing is not None:
        if (existing.tenant_id, existing.created_by, existing.reference, existing.reason) != (
            tenant_id,
            actor_id,
            reference,
            reason,
        ):
            raise DeletionGovernanceError("idempotency_key_conflict", "Ключ занят другим запретом.")
        return existing
    executing = await session.scalar(
        select(TenantDeletionApproval.id)
        .where(
            TenantDeletionApproval.tenant_id == tenant_id,
            TenantDeletionApproval.status == "executing",
        )
        .limit(1)
    )
    if executing is not None:
        raise DeletionGovernanceError(
            "decommission_already_started",
            "Удаление уже начато: новый запрет установить нельзя.",
        )
    hold = TenantLegalHold(
        id=identifier,
        tenant_id=tenant_id,
        created_by=actor_id,
        reference=reference,
        reason=reason,
    )
    session.add(hold)
    await session.flush()
    await _audit(session, "legal_hold.created", tenant_id, actor_id, hold.id)
    return hold


async def release_hold(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    hold_id: UUID,
    reason: str,
) -> TenantLegalHold:
    await _lock_organization(session, tenant_id)
    await require_active_operator(session, actor_id)
    hold = await session.get(TenantLegalHold, hold_id)
    if hold is None or hold.tenant_id != tenant_id:
        raise DeletionGovernanceError("legal_hold_not_found", "Запрет не найден.", 404)
    if hold.released_at is None:
        hold.released_at = datetime.now(UTC)
        hold.released_by = actor_id
        hold.release_reason = reason
        await _audit(session, "legal_hold.released", tenant_id, actor_id, hold.id)
    return hold


async def build_target(
    session: AsyncSession,
    organization: Organization,
    placement: TenantDatabasePlacement,
    backup_operation_id: UUID,
    source_database: bool,
) -> dict[str, object]:
    backup = await session.get(TenantDatabaseOperation, backup_operation_id)
    if (
        backup is None
        or backup.tenant_id != organization.id
        or backup.placement_id != placement.id
        or backup.status != "succeeded"
        or backup.operation_type not in {"backup", "move"}
        or not isinstance(backup.result, dict)
    ):
        raise DeletionGovernanceError(
            "tdm_backup_not_verified", "Нужна успешная копия этого размещения."
        )
    prefix = "" if backup.operation_type == "backup" else "backup_"
    metadata = {
        name: backup.result.get(prefix + name)
        for name in (
            "object_key",
            "sha256",
            "database_instance_id",
        )
    }
    if any(not isinstance(value, str) or not value for value in metadata.values()):
        raise DeletionGovernanceError(
            "tdm_backup_artifact_incomplete", "Неполные сведения о копии."
        )
    target: dict[str, object] = {
        "database_name": placement.database_name,
        "database_cluster_id": str(placement.cluster_id),
        "backup_operation_id": str(backup.id),
        "backup_object_key": metadata["object_key"],
        "backup_sha256": metadata["sha256"],
        "backup_database_instance_id": metadata["database_instance_id"],
        "source_database": source_database,
        "organization_deactivated": not source_database,
        "placement_version": placement.placement_version,
        "credential_version": placement.credential_version,
    }
    if source_database:
        result, payload = backup.result, backup.payload
        source_cluster_id = result.get("source_cluster_id") or payload.get("source_cluster_id")
        source_name = result.get("source_database_name") or payload.get("source_database_name")
        runtime = payload.get("source_runtime_secret_ref")
        migration = payload.get("source_migration_secret_ref")
        if (
            backup.operation_type != "move"
            or placement.status != "ready"
            or not all(
                isinstance(value, str) and value
                for value in (
                    source_cluster_id,
                    source_name,
                    runtime,
                    migration,
                )
            )
            or str(source_cluster_id) == str(placement.cluster_id)
        ):
            raise DeletionGovernanceError(
                "move_source_metadata_invalid", "Не подтверждена исходная БД."
            )
        try:
            cluster_id = UUID(str(source_cluster_id))
        except ValueError:
            raise DeletionGovernanceError(
                "move_source_metadata_invalid", "Неверный кластер."
            ) from None
        if await session.get(DatabaseCluster, cluster_id) is None:
            raise DeletionGovernanceError("move_source_metadata_invalid", "Кластер не найден.")
        target.update(
            {
                "database_name": source_name,
                "database_cluster_id": str(cluster_id),
                "source_runtime_secret_ref": runtime,
                "source_migration_secret_ref": migration,
            }
        )
    elif organization.is_active or placement.status not in {"ready", "deleting"}:
        raise DeletionGovernanceError(
            "organization_still_active",
            "Нужна неактивная организация и готовое к удалению размещение.",
        )
    return target


async def _placement(session: AsyncSession, tenant_id: UUID) -> TenantDatabasePlacement:
    placement = await session.scalar(
        select(TenantDatabasePlacement)
        .where(
            TenantDatabasePlacement.tenant_id == tenant_id,
        )
        .execution_options(populate_existing=True)
        .with_for_update()
    )
    if placement is None:
        raise DeletionGovernanceError("tenant_placement_not_found", "Размещение не найдено.", 404)
    return placement


async def request_approval(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    *,
    identifier: UUID,
    backup_operation_id: UUID,
    source_database: bool,
    reference: str,
    reason: str,
    retention_not_before: datetime,
) -> TenantDeletionApproval:
    organization = await _lock_organization(session, tenant_id)
    await require_active_operator(session, actor_id)
    existing = await session.get(TenantDeletionApproval, identifier)
    if existing is not None:
        if (
            existing.tenant_id != tenant_id
            or existing.requested_by != actor_id
            or existing.reference != reference
            or existing.reason != reason
            or existing.retention_not_before != retention_not_before
            or existing.target_payload.get("backup_operation_id") != str(backup_operation_id)
            or existing.target_payload.get("source_database") != source_database
        ):
            raise DeletionGovernanceError("idempotency_key_conflict", "Ключ занят другой заявкой.")
        return existing
    await _no_active_holds(session, tenant_id)
    placement = await _placement(session, tenant_id)
    now = datetime.now(UTC)
    approval = TenantDeletionApproval(
        id=identifier,
        tenant_id=tenant_id,
        placement_id=placement.id,
        placement_version=placement.placement_version,
        target_payload=await build_target(
            session,
            organization,
            placement,
            backup_operation_id,
            source_database,
        ),
        reference=reference,
        reason=reason,
        retention_not_before=retention_not_before,
        requested_by=actor_id,
        expires_at=now + timedelta(hours=24),
    )
    session.add(approval)
    await session.flush()
    await _audit(session, "deletion_approval.requested", tenant_id, actor_id, approval.id)
    return approval


async def _approval(
    session: AsyncSession,
    tenant_id: UUID,
    approval_id: UUID,
) -> TenantDeletionApproval:
    approval = await session.scalar(
        select(TenantDeletionApproval)
        .where(
            TenantDeletionApproval.id == approval_id,
        )
        .execution_options(populate_existing=True)
    )
    if approval is None or approval.tenant_id != tenant_id:
        raise DeletionGovernanceError("deletion_approval_not_found", "Заявка не найдена.", 404)
    return approval


async def _check_current(
    session: AsyncSession,
    organization: Organization,
    approval: TenantDeletionApproval,
) -> TenantDatabasePlacement:
    placement = await _placement(session, organization.id)
    if approval.placement_id != placement.id or approval.target_payload != await build_target(
        session,
        organization,
        placement,
        UUID(str(approval.target_payload["backup_operation_id"])),
        approval.target_payload["source_database"] is True,
    ):
        raise DeletionGovernanceError(
            "deletion_target_changed", "Размещение или резервная копия изменились."
        )
    return placement


async def decide_approval(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    approval_id: UUID,
    decision: str,
    reason: str,
) -> TenantDeletionApproval:
    organization = await _lock_organization(session, tenant_id)
    await require_active_operator(session, actor_id)
    approval = await _approval(session, tenant_id, approval_id)
    now = datetime.now(UTC)
    if decision == "approve":
        if approval.status != "pending" or approval.expires_at <= now:
            raise DeletionGovernanceError("approval_not_pending", "Заявка закрыта или срок истёк.")
        if actor_id == approval.requested_by:
            raise DeletionGovernanceError(
                "tdm_dual_control_required", "Нужен другой оператор.", 403
            )
        await require_active_operator(session, approval.requested_by)
        await _no_active_holds(session, tenant_id)
        await _check_current(session, organization, approval)
        approval.approved_by, approval.approved_at, approval.status = actor_id, now, "approved"
        approval.approved_reason = reason
    else:
        if decision not in {"reject", "revoke"} or approval.status not in {"pending", "approved"}:
            raise DeletionGovernanceError(
                "approval_closed", "Решение уже закрыто или удаление начато."
            )
        if decision == "reject" and (
            approval.status != "pending" or actor_id == approval.requested_by
        ):
            raise DeletionGovernanceError(
                "tdm_dual_control_required", "Нужен другой согласующий.", 403
            )
        approval.status = "rejected" if decision == "reject" else "revoked"
        approval.closed_by, approval.closed_at, approval.close_reason = actor_id, now, reason
    await _audit(session, f"deletion_approval.{decision}", tenant_id, actor_id, approval.id)
    return approval


async def enqueue_approved_deletion(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    approval_id: UUID,
    key: str,
) -> TenantDatabaseOperation:
    organization = await _lock_organization(session, tenant_id)
    await require_active_operator(session, actor_id)
    approval = await _approval(session, tenant_id, approval_id)
    if approval.requested_by != actor_id:
        raise DeletionGovernanceError(
            "approval_requester_required", "Запуск доступен инициатору.", 403
        )
    if approval.operation_id is not None:
        operation = await session.get(TenantDatabaseOperation, approval.operation_id)
        if operation is not None and operation.idempotency_key == key:
            return operation
        raise DeletionGovernanceError("approval_already_used", "Заявка уже связана с операцией.")
    await _valid_approved(session, organization, approval)
    other = await session.scalar(
        select(TenantDeletionApproval.id)
        .where(
            TenantDeletionApproval.tenant_id == tenant_id,
            TenantDeletionApproval.id != approval.id,
            TenantDeletionApproval.status.in_({"approved", "executing"}),
            TenantDeletionApproval.operation_id.is_not(None),
        )
        .limit(1)
    )
    if other is not None:
        raise DeletionGovernanceError(
            "decommission_already_queued",
            "Другая операция удаления организации ещё не закрыта.",
        )
    placement = await _check_current(session, organization, approval)
    operation = await enqueue_operation(
        session,
        idempotency_key=key,
        tenant_id=tenant_id,
        placement_id=placement.id,
        operation_type="decommission",
        payload={**approval.target_payload, "approval_id": str(approval.id)},
        requested_by=actor_id,
        correlation_id=uuid4(),
    )
    approval.operation_id = operation.id
    if approval.target_payload["source_database"] is not True:
        placement.status = "deleting"
    await _audit(session, "decommission.requested", tenant_id, actor_id, approval.id)
    return operation


async def _valid_approved(
    session: AsyncSession,
    organization: Organization,
    approval: TenantDeletionApproval,
) -> None:
    now = datetime.now(UTC)
    if approval.status != "approved" or approval.expires_at <= now:
        raise DeletionGovernanceError("approval_not_valid", "Нет действующего согласования.")
    if approval.retention_not_before > now:
        raise DeletionGovernanceError(
            "deletion_retention_active", "Указанный срок хранения не истёк."
        )
    if approval.approved_by is None or approval.approved_by == approval.requested_by:
        raise DeletionGovernanceError("tdm_dual_control_required", "Нет второго согласующего.", 403)
    await require_active_operator(session, approval.requested_by)
    await require_active_operator(session, approval.approved_by)
    await _no_active_holds(session, organization.id)


async def check_execution(
    session: AsyncSession,
    approval_id: UUID,
    operation_id: UUID,
    *,
    begin: bool = False,
) -> TenantDeletionApproval:
    initial = await session.get(TenantDeletionApproval, approval_id)
    if initial is None:
        raise DeletionGovernanceError(
            "deletion_approval_not_found", "Нет постоянного согласования."
        )
    organization = await _lock_organization(session, initial.tenant_id)
    # Обновляем объект после ожидания общей блокировки организации.
    await session.refresh(initial)
    approval = initial
    operation = await session.get(TenantDatabaseOperation, operation_id)
    now = datetime.now(UTC)
    if (
        operation is None
        or operation.id != approval.operation_id
        or operation.tenant_id != approval.tenant_id
        or operation.placement_id != approval.placement_id
        or operation.operation_type != "decommission"
        or operation.status != "running"
        or operation.lease_expires_at is None
        or operation.lease_expires_at <= now
        or operation.requested_by != approval.requested_by
        or operation.payload != {**approval.target_payload, "approval_id": str(approval.id)}
    ):
        raise DeletionGovernanceError(
            "decommission_approval_mismatch", "Согласование не соответствует операции."
        )
    if approval.status == "executing":
        return approval
    await _valid_approved(session, organization, approval)
    await _check_current(session, organization, approval)
    if begin:
        approval.status = "executing"
        approval.execution_started_at = now
        await _audit(
            session,
            "decommission.irreversible_start",
            approval.tenant_id,
            approval.requested_by,
            approval.id,
        )
    return approval


async def _audit(
    session: AsyncSession,
    action: str,
    tenant_id: UUID,
    actor_id: UUID,
    identifier: UUID,
) -> None:
    await identity_audit_recorder.record(
        session,
        "tdm." + action,
        tenant_id=tenant_id,
        actor_id=actor_id,
        details={"record_id": str(identifier)},
    )


async def validate_deletion_retry(
    session: AsyncSession, operation: TenantDatabaseOperation
) -> None:
    organization = await _lock_organization(session, operation.tenant_id)
    approval = await session.scalar(
        select(TenantDeletionApproval)
        .where(
            TenantDeletionApproval.operation_id == operation.id,
        )
        .execution_options(populate_existing=True)
    )
    if (
        approval is None
        or approval.status not in {"approved", "executing"}
        or operation.payload != {**approval.target_payload, "approval_id": str(approval.id)}
    ):
        raise DeletionGovernanceError("approval_not_valid", "Согласование не допускает повтор.")
    if approval.status == "approved":
        await _valid_approved(session, organization, approval)
        await _check_current(session, organization, approval)


async def cancel_deletion_approval(
    session: AsyncSession,
    operation: TenantDatabaseOperation,
    actor_id: UUID,
) -> None:
    await _lock_organization(session, operation.tenant_id)
    approval = await session.scalar(
        select(TenantDeletionApproval)
        .where(
            TenantDeletionApproval.operation_id == operation.id,
        )
        .execution_options(populate_existing=True)
    )
    if approval is not None:
        if approval.status in {"executing", "executed"}:
            raise DeletionGovernanceError("decommission_already_started", "Удаление уже начато.")
        if approval.status == "approved":
            approval.status, approval.closed_by = "revoked", actor_id
            approval.closed_at = datetime.now(UTC)
            approval.close_reason = "Операция отменена оператором до начала удаления."
